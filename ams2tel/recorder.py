"""Turns a stream of shared memory snapshots into saved laps."""
import json
import os
import threading
import time
from datetime import datetime
from pathlib import Path

from . import shared_memory as sm

COLUMNS = ("d", "t", "speed", "throttle", "brake", "steer", "gear", "rpm", "drs", "x", "z")
SETTLE_SECONDS = 1.0   # the game posts the official lap time slightly after the line


def _text(raw):
    return raw.decode("utf-8", "replace").strip()


class Recorder:
    def __init__(self, lap_dir, own_name=lambda: "", clock=time.time):
        self.clock = clock
        self.own_name = own_name      # name typed in Settings; may be empty or wrong
        self._detected = None         # name worked out from the game instead
        self.lap_dir = Path(lap_dir)
        self.lap_dir.mkdir(parents=True, exist_ok=True)
        self.status = {"state": "waiting", "message": "Waiting for Automobilista 2",
                       "saved": 0, "note": ""}
        self._pending = None          # finished lap waiting for its official time
        self._reset()
        self._key = None
        self._race_state = None
        self._race_start = None       # when the lights went out, if we saw it

    def _reset(self):
        self._rows = []
        self._lap_no = None
        self._invalid = False
        self._sectors = {}
        self._sector = None
        self._lap_driven = None

    def _own_driver(self, data):
        """Our driver's name in this session, or None if it is not known yet.

        A typed name only counts if somebody in the session has it. Otherwise use
        the car on screen when driving first started, which is our own, and stay
        with it while that driver is present, so spectating changes nothing.
        """
        count = max(0, min(data.mNumParticipants, 64))
        present = {_text(p.mName).casefold(): _text(p.mName) for p in data.mParticipantInfo[:count]}
        typed = self.own_name().strip().casefold()
        if typed in present:
            return present[typed]
        if self._detected is None or self._detected.casefold() not in present:
            if data.mGameState != sm.GAME_PLAYING:
                return None
            self._detected = _text(data.mParticipantInfo[data.mViewedParticipantIndex].mName)
        return self._detected

    def _finish_if_over(self, data, now):
        """The game can leave driving mode on the finish line of the last lap."""
        if not self._rows or not self._key:
            return
        length, name = self._length, self._key[-1]
        for i in range(max(0, min(data.mNumParticipants, 64))):
            if _text(data.mParticipantInfo[i].mName) == name:
                official = data.mLastLapTimes[i]
                # a new time, not the previous lap's, which may be nearly the same
                timed = official != self._posted and abs(official - self._rows[-1][1]) < 1
                if self._rows[-1][0] > 0.98 * length and timed:
                    self._finish(data, i, length, now)
                return

    def feed(self, data, now):
        self.tick(data, now)

        if data.mVersion != sm.VERSION:
            self.status.update(state="error", message=
                f"Game shared memory is version {data.mVersion}, this tool expects {sm.VERSION}")
            return
        if data.mGameState == sm.GAME_RESTARTING:
            self._reset()
            self._race_start = None
        if data.mRaceState != self._race_state:
            if self._race_state == sm.RACE_NOT_STARTED and data.mRaceState == sm.RACE_RACING:
                self._race_start = round(self.clock())
            elif data.mRaceState == sm.RACE_NOT_STARTED:
                self._race_start = None
            self._race_state = data.mRaceState
        idx = data.mViewedParticipantIndex
        if data.mGameState not in (sm.GAME_PLAYING, sm.GAME_MENU_TIME_TICKING) or not 0 <= idx < 64:
            self._finish_if_over(data, now)
            self.status.update(state="idle", message="Connected. Waiting until you are on track")
            return

        p = data.mParticipantInfo[idx]
        name, own = _text(p.mName), self._own_driver(data)
        if name != own:
            # Spectating: the speed would be theirs and the pedals ours.
            self._finish_if_over(data, now)
            # On the line, keep the lap a little longer: its time may still be coming.
            if not (self._rows and self._rows[-1][0] > 0.98 * self._length):
                self._reset()
            self.status.update(state="idle", message=
                f"Watching {name}. Only {own} is recorded" if own else "Waiting until you are on track")
            return
        length = data.mTrackLength
        if length <= 0:
            return
        self._length = length
        track = _text(data.mTrackLocation)
        variation = _text(data.mTrackVariation)
        key = (track, variation, _text(data.mCarName), data.mSessionState, name)
        if key != self._key:
            self._key = key
            self._reset()

        d, t = p.mCurrentLapDistance, data.mCurrentTime
        lap_no = p.mCurrentLap

        # A new lap shows up as a counter change and/or the distance wrapping,
        # not necessarily on the same frame.
        counter_changed = self._lap_no is not None and lap_no != self._lap_no
        wrapped = bool(self._rows) and self._rows[-1][0] - d > 0.5 * length
        self._lap_no = lap_no
        if counter_changed or wrapped:
            just_started = bool(self._rows) and self._rows[-1][0] < 0.1 * length
            if not just_started:
                self._finish(data, idx, length, now)

        self.status.update(state="recording", message=
            f"Recording {name} at {track} {variation} - lap {lap_no}".replace("  ", " "))

        if d < 0 or d > length + 50 or t < 0:
            return
        if self._rows:
            last_d, last_t = self._rows[-1][0], self._rows[-1][1]
            if t < last_t - 2 and last_d < 0.1 * length:
                self._rows, self._sectors = [], {}      # timer reset just after the line
            elif last_d - d > 200:
                self._rows, self._sectors = [], {}      # reset to pits / teleport
                self._invalid = False
            elif d <= last_d or t <= last_t:
                return
        # Just after the line the distance can still read "end of the old lap".
        elif self._pending and d > 0.5 * length:
            return

        if 0.1 * length < d < 0.9 * length:       # the counter is reliable away from the line
            self._lap_driven = lap_no
        self._posted = data.mLastLapTimes[idx]
        self._invalid = self._invalid or bool(data.mLapInvalidated)
        if p.mCurrentSector != self._sector:      # can lag a frame behind the line
            self._sector = p.mCurrentSector
            self._sectors[self._sector] = d
        self._rows.append((
            round(d, 2), round(t, 3), round(data.mSpeed * 3.6, 1),
            # pedals as pressed: the filtered values include gear-shift cuts and blips
            round(data.mUnfilteredThrottle * 100, 1), round(data.mUnfilteredBrake * 100, 1),
            round(data.mSteering, 3), data.mGear, round(data.mRpm),
            1 if data.mDrsState & sm.DRS_ACTIVE else 0,
            round(p.mWorldPosition[0], 2), round(p.mWorldPosition[2], 2),
        ))

    def _finish(self, data, idx, length, now):
        rows, invalid, sectors = self._rows, self._invalid, self._sectors
        key, lap_driven = self._key, self._lap_driven
        self._lap_driven = None
        self._rows, self._invalid, self._sectors = [], False, {}
        # Only whole laps: from the line to the line with no holes.
        problem = None
        if len(rows) < 100 or rows[0][0] > max(150, 0.03 * length):
            problem = "it did not start at the line"
        elif rows[-1][0] < 0.95 * length:
            problem = "it was cut short"
        elif any(b[0] - a[0] > 150 for a, b in zip(rows, rows[1:])):
            problem = "part of it was not recorded"
        self.status["note"] = f"Last lap not saved: {problem}" if problem else ""
        if problem:
            return
        if self._pending:
            self._save(data)
        self._pending = {
            "ready_at": now + SETTLE_SECONDS, "idx": idx, "rows": rows,
            "meta": {
                "track": key[0], "variation": key[1], "car": key[2],
                "carClass": _text(data.mCarClassName),
                "driver": _text(data.mParticipantInfo[idx].mName),
                "session": key[3], "trackLength": round(length, 1),
                "valid": not invalid,
                "sectors": [round(sectors[s], 1) for s in sorted(sectors)][1:],
                "trackTemp": round(data.mTrackTemperature, 1),
                "compound": _text(data.mTyreCompound[0].value),
                "drsFitted": bool(data.mDrsState & sm.DRS_INSTALLED),
                "lapNumber": lap_driven,
                "endedAt": round(self.clock(), 1),
                # only races start at the same moment for everybody
                "raceStart": self._race_start if key[3] == sm.SESSION_RACE else None,
            },
        }

    def _save(self, data):
        lap, self._pending = self._pending, None
        measured = lap["rows"][-1][1]
        official = data.mLastLapTimes[lap["idx"]] if data is not None else -1
        if not (official > 0 and abs(official - measured) < 2):
            official = data.mLastLapTime if data is not None else -1
        lap_time = official if official > 0 and abs(official - measured) < 2 else measured
        if data is not None and lap["meta"]["session"] == sm.SESSION_RACE:
            for i in range(max(0, min(data.mNumParticipants, 64))):
                if _text(data.mParticipantInfo[i].mName) == lap["meta"]["driver"]:
                    lap["meta"].update(position=data.mParticipantInfo[i].mRacePosition,
                                       finished=int(data.mRaceStates[i] == sm.RACE_FINISHED))
        stamp = datetime.now()
        lap_id = stamp.strftime("%Y%m%d-%H%M%S-%f")
        meta = dict(lap["meta"], id=lap_id, lapTime=round(lap_time, 3),
                    recorded=stamp.isoformat(timespec="seconds"))
        columns = {name: [row[i] for row in lap["rows"]] for i, name in enumerate(COLUMNS)}
        target = self.lap_dir / f"{lap_id}.json"
        temp = target.with_suffix(".tmp")
        temp.write_text(json.dumps({"meta": meta, "data": columns}), encoding="utf-8")
        os.replace(temp, target)
        self.status["saved"] += 1

    def tick(self, data, now):
        """Save a finished lap once the game has had time to post its time."""
        if self._pending and now >= self._pending["ready_at"]:
            self._save(data)

    def flush(self, data=None):
        if self._pending:
            self._save(data)


def run_forever(recorder, reader, stop: threading.Event, hz=100):
    data, last_seq, last_change = None, None, time.monotonic()
    while not stop.is_set():
        data = reader.read()
        now = time.monotonic()
        if data is None:
            if not reader.open():
                recorder.status.update(state="waiting", message=
                    "Waiting for Automobilista 2 (is Shared Memory set to Project CARS 2?)")
                stop.wait(1.0)
            else:
                stop.wait(0.001)
            continue
        if data.mSequenceNumber != last_seq:
            last_seq, last_change = data.mSequenceNumber, now
            try:
                recorder.feed(data, now)
            except Exception as error:   # keep recording; show the problem in the page
                recorder.status.update(state="error", message=f"Recorder error: {error!r}")
        else:
            recorder.tick(data, now)     # paused right after the line, for example
            if now - last_change > 5:
                reader.close()           # let the mapping go if the game has exited
                last_change = now
        time.sleep(1 / hz)               # finer timer than Event.wait on Windows
    recorder.flush(data)
