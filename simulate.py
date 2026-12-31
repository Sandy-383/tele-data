"""Pretends to be the game, so you can try the viewer without driving.

Run `python run.py --data demo` in one window, then `python simulate.py`
in another. The data is invented. Do not run it while Automobilista 2 is open.
"""
import argparse
import ctypes as C
import math
import mmap
import random
import time

from ams2tel import shared_memory as sm

LENGTH = 4000.0
CORNERS = [(520, 95, 70), (980, 150, 90), (1500, 80, 60), (2150, 210, 120),
           (2700, 110, 80), (3200, 160, 100), (3650, 90, 60)]  # distance, km/h, width


def target_speed(d, pace):
    speed = 300.0
    for centre, apex, width in CORNERS:
        ahead = centre - d
        # long braking zone before the corner, shorter acceleration after it
        reach = width * (2.2 if ahead > 0 else 4.0)
        closeness = max(0.0, 1 - abs(ahead) / reach)
        speed = min(speed, 300 - (300 - apex * pace) * closeness ** 0.8)
    return speed


def position(d):
    a = 2 * math.pi * d / LENGTH
    r = 560 + 150 * math.sin(3 * a) + 60 * math.cos(5 * a)
    return r * math.cos(a), r * math.sin(a) * 0.7


def laps(count, hz=60):
    """Yields one SharedMemory snapshot per simulated frame."""
    data = sm.SharedMemory()
    data.mVersion = sm.VERSION
    data.mGameState = sm.GAME_PLAYING
    data.mSessionState = 1
    data.mViewedParticipantIndex = 0
    data.mNumParticipants = 1
    data.mTrackLocation = b"Demo Circuit"
    data.mTrackVariation = b"Invented"
    data.mTrackLength = LENGTH
    data.mCarName = b"Demo Car"
    data.mTyreCompound[0].value = b"Soft"
    data.mTrackTemperature = 32
    p = data.mParticipantInfo[0]
    p.mIsActive, p.mName = True, b"Demo Driver"

    rng = random.Random(7)
    d, t, speed, lap = 0.0, 0.0, 280.0, 1
    pace = 1.0
    while lap <= count:
        d += speed / 3.6 / hz
        t += 1 / hz
        if d >= LENGTH:
            data.mLastLapTime = data.mLastLapTimes[0] = t
            d, t, lap = d - LENGTH, 0.0, lap + 1
            pace = rng.uniform(0.95, 1.06)
        target = target_speed(d, pace)
        braking = target_speed((d + 45) % LENGTH, pace) < speed - 4
        if braking:
            throttle, brake = 0.0, min(1.0, (speed - target_speed((d + 45) % LENGTH, pace)) / 35)
            speed = max(target, speed - 130 / hz)
        else:
            throttle, brake = min(1.0, max(0.25, (target - speed + 12) / 25)), 0.0
            speed = min(target, speed + 45 / hz * (1.3 - speed / 330))
        gear = min(8, max(2, int(speed // 38) + 1))
        data.mCurrentTime = t
        data.mSpeed = speed / 3.6
        data.mThrottle, data.mBrake = throttle, brake
        data.mUnfilteredThrottle, data.mUnfilteredBrake = throttle, brake
        data.mSteering = max(-1, min(1, (300 - target) / 300 * math.sin(d / 180)))
        data.mGear = gear
        data.mRpm = 6500 + (speed % 38) / 38 * 5000
        x, z = position(d)
        p.mWorldPosition[0], p.mWorldPosition[2] = x, z
        p.mCurrentLapDistance = d
        p.mCurrentLap = lap
        p.mCurrentSector = min(2, int(3 * d / LENGTH))
        data.mSequenceNumber += 2
        yield data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--laps", type=int, default=4)
    parser.add_argument("--speed", type=float, default=8, help="times faster than real time")
    args = parser.parse_args()

    if sm.Reader().open():
        raise SystemExit("Shared memory already exists (is the game running?). Not overwriting it.")
    memory = mmap.mmap(-1, C.sizeof(sm.SharedMemory), tagname=sm.MAP_NAME)
    print(f"Simulating {args.laps} laps...")
    start = time.monotonic()
    # one extra lap so the last one gets finished and saved
    for frame, data in enumerate(laps(args.laps + 1)):
        offset = sm.SharedMemory.mSequenceNumber.offset
        memory[offset:offset + 4] = (data.mSequenceNumber - 1).to_bytes(4, "little")
        frame_bytes = bytearray(bytes(data))
        frame_bytes[offset:offset + 4] = (data.mSequenceNumber - 1).to_bytes(4, "little")
        memory[:] = bytes(frame_bytes)
        memory[offset:offset + 4] = data.mSequenceNumber.to_bytes(4, "little")
        delay = start + frame / 60 / args.speed - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        if data.mParticipantInfo[0].mCurrentLap > args.laps and data.mCurrentTime > 8:
            break
    print("Done.")


if __name__ == "__main__":
    main()
