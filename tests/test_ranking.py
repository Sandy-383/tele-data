"""Runs ams2tel/web/ranking.js with Node. Skipped where Node is not installed."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parent.parent / "ams2tel" / "web" / "ranking.js"
RUN = """const fs = require('fs'), vm = require('vm');
vm.runInThisContext(fs.readFileSync(process.argv[1], 'utf8') + ';globalThis.rank = rankDrivers;globalThis.table = championshipTable');
const [races, cup] = JSON.parse(fs.readFileSync(0, 'utf8'));
console.log(JSON.stringify(cup ? table(races, cup) : rank(races)));"""


def run(races, cup=None):
    done = subprocess.run(["node", "-e", RUN, str(SCRIPT)], input=json.dumps([races, cup]), capture_output=True, text=True)
    if done.returncode:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def rank(*races):
    found = run([{"id": str(i), "laps": [m for driver in race for m in driver]} for i, race in enumerate(races)])
    return found["drivers"], [r["scores"] for r in found["scored"]]


def drive(name, times, session=5, clock=0, car="GT3", invalid=(), **extra):
    laps, now = [], 1000.0 + clock
    for n, t in enumerate(times, 1):
        now += t
        laps.append({"driver": name, "lapTime": t, "valid": n not in invalid, "carClass": car, "endedAt": now,
                     "raceStart": 1000 + clock, "event": {"session": session, "lap": n, "estimated": False}, **extra})
    return laps


@unittest.skipUnless(shutil.which("node"), "Node is not installed")
class RankingTests(unittest.TestCase):
    def test_perfect_race_is_100(self):
        drivers, _ = rank([drive("a", [90] * 6), drive("b", [91] * 6), drive("a", [88], 3), drive("b", [89], 3)])
        self.assertEqual((drivers[0]["name"], drivers[0]["rating"]), ("a", 100))
        self.assertTrue(50 < drivers[1]["rating"] < 100)
        self.assertEqual(drivers[0]["parts"], dict.fromkeys(drivers[0]["parts"], 100))

    def test_missing_qualifying_costs_nothing(self):
        drivers, scores = rank([drive("a", [90] * 6), drive("b", [91] * 6), drive("b", [89], 3)])
        self.assertEqual(drivers[0]["rating"], 100)
        self.assertIsNone(scores[0]["a"]["parts"]["qualifying"])
        self.assertIsNone(scores[0]["b"]["parts"]["qualifying"])      # alone in qualifying

    def test_places_from_the_game_beat_the_clock(self):
        a, b, c = drive("a", [90] * 6), drive("b", [91] * 6), drive("c", [89] * 4)
        places = lambda s: {n: s[0][n]["place"] for n in s[0]}
        _, scores = rank([a, b, c])
        self.assertEqual(places(scores), {"a": 1, "b": 2, "c": 3})    # c was quick but stopped early
        self.assertTrue(scores[0]["a"]["estimated"])
        for laps, position, finished in ((a, 4, 1), (b, 2, 1), (c, 1, 0)):
            for m in laps:
                m.update(position=position, finished=finished)
        _, scores = rank([a, b, c])
        self.assertEqual(places(scores), {"b": 1, "a": 2, "c": 3})
        self.assertFalse(scores[0]["a"]["estimated"])

    def test_wrong_pc_clock_does_not_change_the_result(self):
        _, scores = rank([drive("a", [90] * 6, clock=500), drive("b", [91] * 6)])
        self.assertEqual(scores[0]["a"]["place"], 1)

    def test_many_invalid_laps_still_count(self):
        messy = drive("a", [95, 90, 120, 90, 90, 90, 80], invalid=(1, 4, 5, 6, 7))
        _, scores = rank([messy, drive("b", [91] * 7)])
        self.assertEqual(scores[0]["a"]["parts"]["pace"], 100)
        self.assertEqual(scores[0]["a"]["parts"]["steady"], 100)      # start, pit stop and shortcut left out
        self.assertAlmostEqual(scores[0]["a"]["parts"]["clean"], 100 * 2 / 7)

    def test_only_compared_within_a_class_and_with_somebody(self):
        drivers, _ = rank([drive("a", [90] * 6), drive("b", [91] * 6), drive("c", [70] * 6, car="P1")])
        self.assertEqual([d["name"] for d in drivers], ["a", "b"])
        self.assertEqual(rank([drive("a", [90] * 6), drive("b", [90, 90])])[0], [])
        self.assertEqual(rank()[0], [])

    def test_racing_more_often_does_not_raise_the_rating(self):
        race = [drive("a", [90] * 6), drive("b", [91] * 6)]
        once, often = rank(race)[0], rank(race, race, race, race)[0]
        self.assertEqual([d["races"] for d in often], [4, 4])
        for x, y in zip(once, often):
            self.assertAlmostEqual(x["rating"], y["rating"])
        # one good race beats many ordinary ones
        ordinary = [drive("b", [91] * 6), drive("d", [90] * 6)]
        drivers = rank(ordinary, ordinary, ordinary, [drive("c", [90] * 6), drive("b", [91] * 6)])[0]
        self.assertLess([d["name"] for d in drivers].index("c"), [d["name"] for d in drivers].index("b"))

    def test_result_does_not_depend_on_how_many_raced(self):
        for others in (1, 2, 5):
            field = [drive("first", [90] * 6), *(drive(f"m{i}", [90.5 + i / 10] * 6) for i in range(others - 1)), drive("last", [92] * 6)]
            _, scores = rank(field)
            self.assertEqual((scores[0]["first"]["parts"]["finish"], scores[0]["last"]["parts"]["finish"]), (100, 0))

    def test_championship(self):
        def race(start, *order, session=5, pole=None):
            laps = [m for i, name in enumerate(order) for m in drive(name, [90 + i] * 6)]
            laps += drive(pole, [80], 3) if pole else []
            return {"id": f"r{start}", "start": start, "session": session, "laps": [dict(m, id=f"{start}-{i}") for i, m in enumerate(laps)]}
        races = [race(300, "b", "a", "c", pole="c"), race(100, "a", "b"), race(200, "a", "b"), race(400, "c", "b"), race(250, "c", session=3)]
        cup = {"start": 200, "end": None, "points": "f1", "bonus": False, "skipped": []}
        points = lambda **change: [(d["name"], d["points"]) for d in run(races, {**cup, **change})["standings"]]
        self.assertEqual(points(), [("b", 61), ("a", 43), ("c", 40)])
        self.assertEqual(points(start=1), [("b", 79), ("a", 68), ("c", 40)])
        self.assertEqual(points(end=300), [("a", 43), ("b", 43), ("c", 15)])         # level on places too: by name
        self.assertEqual(points(skipped=["400-3"]), [("a", 43), ("b", 43), ("c", 15)])
        self.assertEqual(points(end=300, bonus=True), [("a", 44), ("b", 44), ("c", 16)])
        self.assertEqual(points(points="close"), [("b", 26), ("a", 18), ("c", 16)])
        self.assertEqual([r["skipped"] for r in run(races, {**cup, "skipped": ["400-3"]})["races"]], [False, False, True])
        self.assertEqual(run([], cup), {"standings": [], "races": [], "unknown": 0})

    def test_wins_break_a_tie_and_early_retirement_scores_nothing(self):
        def race(start, *drivers):
            return {"id": str(start), "start": start, "session": 5, "laps": [dict(m, id="x") for d in drivers for m in d]}
        cup = {"start": 0, "end": None, "points": "f1", "bonus": False, "skipped": []}
        found = run([race(1, drive("a", [90] * 6), drive("b", [89] * 2), drive("c", [91] * 3))], cup)
        self.assertEqual([(d["name"], d["points"]) for d in found["standings"]], [("a", 25), ("c", 18), ("b", 0)])
        old = drive("a", [90] * 3) + drive("b", [91] * 3)
        for m in old:
            m["event"]["estimated"] = True
        self.assertEqual(run([race(1, old)], cup)["unknown"], 1)

    def test_result_of_one_race(self):
        def race(start, *order, session=5):
            laps = [m for i, name in enumerate(order) for m in drive(name, [90 + i] * 6)]
            return {"id": f"r{start}", "start": start, "session": session, "laps": [dict(m, id=f"{start}-{i}") for i, m in enumerate(laps)]}
        races = [race(300, "b", "a", "c"), race(100, "a", "b"), race(200, "a", "b")]
        cup = {"name": "Cup", "start": 150, "end": None, "points": "close", "bonus": False, "skipped": []}
        old = {**cup, "name": "Old", "start": 1, "end": 350, "points": "f1"}

        def result(index, *cups):
            script = RUN.split(";globalThis")[0] + "');console.log(JSON.stringify(raceResult(...JSON.parse(fs.readFileSync(0, 'utf8')))))"
            done = subprocess.run(["node", "-e", script, str(SCRIPT)], input=json.dumps([races[index], races, cups]), capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            return json.loads(done.stdout)
        short = lambda r: (r["championship"], r["round"], [(d["name"], d["points"]) for d in r["order"]])
        self.assertEqual(short(result(0)), (None, None, [("b", 25), ("a", 18), ("c", 15)]))        # plain F1 points
        self.assertEqual(short(result(0, old, cup)), ("Cup", 2, [("b", 10), ("a", 8), ("c", 6)]))  # the running one first
        self.assertEqual(short(result(1, old, cup)), ("Old", 1, [("a", 25), ("b", 18)]))
        self.assertEqual(short(result(0, {**cup, "skipped": ["200-0"]}))[:2], ("Cup", 1))           # left-out races are no rounds
        self.assertEqual(short(result(0, {**cup, "skipped": ["300-0"]}))[:2], (None, None))


if __name__ == "__main__":
    unittest.main()
