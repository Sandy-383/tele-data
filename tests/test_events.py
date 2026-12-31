import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ams2tel.events import assign

T = 1_800_000_000


def run(driver, start, count, session=5, track="Interlagos", first=1, lap=100.0, **extra):
    laps = []
    for i in range(count):
        laps.append({"id": f"{driver}-{start}-{i}", "driver": driver, "track": track, "variation": "GP",
                     "session": session, "lapTime": lap, "endedAt": T + start + lap * (i + 1),
                     "lapNumber": first + i, **extra})
    return laps


def groups(*runs):
    laps = [lap for r in runs for lap in r]
    found = {}
    events = assign(laps)
    for lap in laps:
        if lap["id"] in events:
            found.setdefault(events[lap["id"]]["id"], []).append(lap["driver"])
    return sorted("".join(sorted(set(v))) + str(len(v)) for v in found.values())


class EventTests(unittest.TestCase):
    def test_one_race_with_everyone(self):
        self.assertEqual(groups(run("a", 0, 5), run("b", 3, 5, lap=102), run("c", 1, 2)), ["abc12"])

    def test_two_races_back_to_back_stay_apart(self):
        first, second = {"raceStart": T}, {"raceStart": T + 400}
        self.assertEqual(groups(run("a", 0, 3, **first), run("b", 2, 3, **first),
                                run("a", 400, 3, **second), run("b", 401, 3, **second)), ["ab6", "ab6"])

    def test_restart_without_known_start_uses_lap_numbers(self):
        self.assertEqual(groups(run("a", 0, 3), run("b", 0, 3), run("a", 330, 3), run("b", 331, 3)),
                         ["ab6", "ab6"])

    def test_missing_laps_do_not_split_a_race(self):
        a = run("a", 0, 12, raceStart=T)
        self.assertEqual(groups(a[:2] + a[9:], run("b", 0, 12, raceStart=T)), ["ab17"])

    def test_other_track_session_or_day_is_separate(self):
        self.assertEqual(groups(run("a", 0, 2), run("b", 0, 2, track="Spa"), run("c", 0, 2, session=3),
                                run("d", 90000, 2)), ["a2", "b2", "c2", "d2"])

    def test_time_trial_is_not_grouped(self):
        self.assertEqual(groups(run("a", 0, 3, session=6)), [])

    def test_laps_from_older_versions(self):
        old = [{"id": f"{d}{i}", "driver": d, "track": "I", "variation": "GP", "session": 5, "lapTime": 90.0,
                "recorded": f"2026-12-28T20:4{i * 2}:0{n}"} for n, d in enumerate("ab") for i in range(2)]
        self.assertEqual(groups(old), ["ab4"])
        self.assertEqual(groups([dict(old[0], recorded="nonsense")]), [])

    def test_qualifying_goes_with_the_next_race(self):
        def cards(*runs):
            laps = [lap for r in runs for lap in r]
            found = assign(laps)
            return [found[r[0]["id"]]["card"] == found[runs[-1][0]["id"]]["card"] for r in runs[:-1]]
        race = run("a", 900, 3) + run("b", 901, 3)
        self.assertEqual(cards(run("a", 0, 3, session=3), run("b", 200, 2, session=3), race), [True, True])
        self.assertEqual(cards(run("c", 0, 3, session=3), race), [False])                   # other people
        self.assertEqual(cards(run("a", 0, 3, session=3, track="Spa"), race), [False])      # other track
        self.assertEqual(cards(run("a", -9000, 3, session=3), race), [False])               # long before
        self.assertEqual(cards(run("a", 1300, 3, session=3), race), [False])                # after it
        self.assertEqual(cards(run("a", 0, 3, session=1), race), [False])                   # practice
        self.assertEqual(cards(run("a", 0, 3, session=3), race, run("a", 1500, 3)), [False, False])

    def test_lap_numbers(self):
        a, b = run("a", 0, 5), run("b", 3, 3)
        del a[1]                                # a missing lap leaves a gap, not a wrong number
        found = assign(a + b)
        self.assertEqual([found[m["id"]]["lap"] for m in a + b], [1, 3, 4, 5, 1, 2, 3])
        self.assertFalse(any(e["estimated"] for e in found.values()))

    def test_lap_numbers_are_counted_when_not_saved(self):
        old = run("a", 0, 3, lapNumber=None)
        found = assign(old)
        self.assertEqual([(found[m["id"]]["lap"], found[m["id"]]["estimated"]) for m in old],
                         [(1, True), (2, True), (3, True)])


if __name__ == "__main__":
    unittest.main()
