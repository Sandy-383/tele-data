import ctypes as C
import json
import mmap
import os
import sys
import tempfile
import threading
import unittest
import unittest.mock
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ams2tel import shared_memory as sm
from ams2tel.recorder import Recorder
from ams2tel.library import Library
from ams2tel.server import make_server
from ams2tel.settings import Settings
import simulate


def record(folder, count, edit=None):
    recorder = Recorder(folder)
    for frame, data in enumerate(simulate.laps(count)):
        if edit:
            edit(frame, data)
        recorder.feed(data, frame / 60)
    recorder.flush(data)
    return [json.loads(p.read_text("utf-8")) for p in sorted(Path(folder).glob("*.json"))]


class RecorderTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_saves_each_completed_lap(self):
        laps = record(self.tmp.name, 3)
        self.assertEqual(len(laps), 3)
        for lap in laps:
            d, t = lap["data"]["d"], lap["data"]["t"]
            self.assertLess(d[0], 20)
            self.assertGreater(d[-1], 3980)
            self.assertEqual(d, sorted(d))
            self.assertAlmostEqual(lap["meta"]["lapTime"], t[-1], delta=0.1)
            self.assertEqual(len(lap["meta"]["sectors"]), 2)

    def test_counter_late_or_early_still_gives_whole_laps(self):
        for shift in (-5, 5):
            with self.subTest(shift=shift), tempfile.TemporaryDirectory() as folder:
                history = []

                def edit(frame, data, history=history, shift=shift):
                    p = data.mParticipantInfo[0]
                    true_lap = p.mCurrentLap if not history else None
                    history.append(true_lap)
                    d = p.mCurrentLapDistance
                    if shift > 0 and d < 300 / 60 * 5 and p.mCurrentLap > 1:
                        p.mCurrentLap -= 1          # counter lags the line
                    if shift < 0 and d > 4000 - 300 / 60 * 5:
                        p.mCurrentLap += 1          # counter runs ahead

                laps = record(folder, 3, edit)
                self.assertEqual(len(laps), 3)
                for lap in laps:
                    self.assertLess(lap["data"]["d"][0], 40)
                    self.assertGreater(lap["data"]["d"][-1], 3970)

    def test_teleport_to_pits_discards_the_lap(self):
        def edit(frame, data):
            p = data.mParticipantInfo[0]
            if p.mCurrentLap == 2 and p.mCurrentLapDistance > 2000:
                p.mCurrentLapDistance -= 1500

        self.assertEqual(len(record(self.tmp.name, 2, edit)), 1)

    def test_invalid_lap_is_flagged(self):
        def edit(frame, data):
            data.mLapInvalidated = data.mParticipantInfo[0].mCurrentLap == 2

        self.assertEqual([l["meta"]["valid"] for l in record(self.tmp.name, 2, edit)], [True, False])

    def test_paused_frames_are_ignored(self):
        def edit(frame, data):
            data.mGameState = 3

        self.assertEqual(record(self.tmp.name, 1, edit), [])


def online(folder, typed, edit, count=3, hold=0):
    """A session with a second driver. edit(frame, data) changes frames; the last
    frame is repeated for `hold` frames, as when a race has ended."""
    recorder = Recorder(folder, lambda: typed)
    frame = 0
    for frame, data in enumerate(simulate.laps(count)):
        data.mNumParticipants = 2
        other = data.mParticipantInfo[1]
        other.mName, other.mIsActive = b"Rival", True
        other.mCurrentLapDistance = (data.mParticipantInfo[0].mCurrentLapDistance + 900) % 4000
        other.mCurrentLap = data.mParticipantInfo[0].mCurrentLap
        data.mViewedParticipantIndex = 0
        if edit and edit(frame, data) == "stop":
            break
        recorder.feed(data, frame / 60)
    for extra in range(hold):
        recorder.feed(data, (frame + extra) / 60)
    recorder.flush(data)
    return [json.loads(p.read_text("utf-8")) for p in sorted(Path(folder).glob("*.json"))]


class OnlineTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def test_right_wrong_and_missing_names_all_record_our_car(self):
        for typed in ("demo driver", "Someone Else", ""):
            with self.subTest(typed=typed), tempfile.TemporaryDirectory() as folder:
                laps = online(folder, typed, None)
                self.assertEqual([l["meta"]["driver"] for l in laps], ["Demo Driver"] * 3)

    def test_spectating_is_not_recorded(self):
        def edit(frame, data):
            if data.mParticipantInfo[0].mCurrentLap == 2:
                data.mViewedParticipantIndex = 1

        for typed in ("Demo Driver", "Someone Else"):
            with self.subTest(typed=typed), tempfile.TemporaryDirectory() as folder:
                laps = online(folder, typed, edit)
                self.assertEqual([l["meta"]["driver"] for l in laps], ["Demo Driver"] * 2)

    def test_menu_open_while_time_runs_keeps_the_lap(self):
        def edit(frame, data):
            data.mGameState = 4 if 1000 < data.mParticipantInfo[0].mCurrentLapDistance < 2000 else 2

        self.assertEqual(len(online(self.tmp.name, "", edit)), 3)

    def test_last_lap_is_kept_when_the_race_ends_on_the_line(self):
        def edit(frame, data):
            if data.mParticipantInfo[0].mCurrentLap == 3:
                data.mGameState = 3
                return "stop"

        # that first frame after the line is no longer driving
        laps = online(self.tmp.name, "", edit, hold=120)
        self.assertEqual(len(laps), 2)

    def test_last_lap_is_kept_when_the_view_jumps_to_another_car(self):
        def edit(frame, data):
            data.mViewedParticipantIndex = 1 if data.mParticipantInfo[0].mCurrentLap == 3 else 0

        self.assertEqual(len(online(self.tmp.name, "", edit)), 2)

    def test_race_start_and_lap_numbers(self):
        now = [1000.0]

        def edit(frame, data):
            now[0] = 1000 + frame / 60
            data.mSessionState = 5
            data.mRaceState = 1 if frame < 120 else 2

        recorder_clock = lambda: now[0]
        with unittest.mock.patch.object(Recorder.__init__, "__defaults__", (lambda: "", recorder_clock)):
            laps = [l["meta"] for l in online(self.tmp.name, "", edit)]
        self.assertEqual([m["lapNumber"] for m in laps], [1, 2, 3])
        self.assertEqual({m["raceStart"] for m in laps}, {1002})
        self.assertAlmostEqual(laps[0]["endedAt"], 1000 + laps[0]["lapTime"], delta=1)

    def test_race_position_and_finish_are_saved(self):
        def edit(frame, data):
            data.mSessionState = sm.SESSION_RACE
            lap = data.mParticipantInfo[0].mCurrentLap
            data.mParticipantInfo[0].mRacePosition = 5 - lap
            data.mRaceStates[0] = sm.RACE_FINISHED if lap > 2 else sm.RACE_RACING
        laps = [lap["meta"] for lap in record(self.tmp.name, 3, edit)]
        self.assertEqual([(m["position"], m["finished"]) for m in laps][:2], [(3, 0), (2, 1)])
        with tempfile.TemporaryDirectory() as folder:       # only races have a result
            self.assertNotIn("position", record(folder, 1, lambda f, d: setattr(d, "mSessionState", 3))[0]["meta"])

    def test_unfinished_lap_is_not_saved_when_leaving(self):
        def edit(frame, data):
            p = data.mParticipantInfo[0]
            if p.mCurrentLap == 2 and p.mCurrentLapDistance > 3950:
                data.mGameState = 1
                return "stop"

        self.assertEqual(len(online(self.tmp.name, "", edit, hold=120)), 1)

    def test_sector_lines_survive_a_late_sector_number(self):
        def edit(frame, data):
            p = data.mParticipantInfo[0]
            if p.mCurrentLapDistance < 6:
                p.mCurrentSector = 2

        for lap in online(self.tmp.name, "", edit):
            first, second = lap["meta"]["sectors"]
            self.assertAlmostEqual(first, 1333, delta=10)
            self.assertAlmostEqual(second, 2667, delta=10)


class MemoryTests(unittest.TestCase):
    def test_reader_reads_what_was_written(self):
        name = f"ams2tel_test_{os.getpid()}"
        reader = sm.Reader(name)
        self.assertIsNone(reader.read())
        memory = mmap.mmap(-1, C.sizeof(sm.SharedMemory), tagname=name)
        source = sm.SharedMemory()
        source.mVersion, source.mRpm, source.mLaunchStage = sm.VERSION, 7000, -1
        memory[:] = bytes(source)
        copy = reader.read()
        self.assertEqual((copy.mVersion, copy.mRpm, copy.mLaunchStage), (14, 7000, -1))
        reader.close()
        memory.close()


class ServerTests(unittest.TestCase):
    def test_lists_serves_and_protects_laps(self):
        with tempfile.TemporaryDirectory() as folder:
            record(Path(folder) / "laps", 1)
            library = Library(folder, Settings(folder))
            server = make_server(Recorder(library.lap_dir), library, 0)
            threading.Thread(target=server.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{server.server_port}"

            def call(path, method="GET", headers={}):
                request = urllib.request.Request(base + path, method=method, headers=headers)
                try:
                    with urllib.request.urlopen(request) as response:
                        return response.status, response.read()
                except urllib.error.HTTPError as error:
                    return error.code, b""

            lap_id = json.loads(call("/api/laps")[1])[0]["id"]
            self.assertEqual(call(f"/api/laps/{lap_id}")[0], 200)
            self.assertEqual(call("/../run.py")[0], 404)
            self.assertEqual(call("/api/laps", headers={"Host": "evil.example"})[0], 403)
            self.assertEqual(call(f"/api/laps/{lap_id}", "DELETE")[0], 501)
            self.assertEqual(call("/api/settings", "POST")[0], 403)
            self.assertEqual(call(f"/api/laps/{lap_id}", "DELETE", {"X-Telemetry": "1"})[0], 501)
            self.assertEqual([m["id"] for m in json.loads(call("/api/laps")[1])], [lap_id])
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
