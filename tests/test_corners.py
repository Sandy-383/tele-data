import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from ams2tel.corners import find


def drive(parts, noise=0.0, seed=1):
    """Follows (metres, total degrees) pieces and returns lap columns."""
    rng = random.Random(seed)
    x = z = heading = d = 0.0
    data = {"d": [], "x": [], "z": []}
    for metres, degrees in parts:
        for _ in range(metres):
            data["d"].append(d)
            data["x"].append(x + rng.uniform(-noise, noise))
            data["z"].append(z + rng.uniform(-noise, noise))
            heading += math.radians(degrees) / metres
            x, z, d = x + math.cos(heading), z + math.sin(heading), d + 1
    return data, d


SQUARE = [(200, 0), (60, -90)] + [(400, 0), (60, -90)] * 3 + [(200, 0)]


class CornerTests(unittest.TestCase):
    def test_square_has_four_right_turns_in_order(self):
        data, length = drive(SQUARE, noise=0.02)
        found = find([data], length)
        self.assertEqual([c["n"] for c in found], [1, 2, 3, 4])
        self.assertEqual({c["side"] for c in found}, {"right"})
        self.assertAlmostEqual(found[0]["apex"], 230, delta=35)

    def test_labels_sit_outside_the_track(self):
        data, length = drive(SQUARE)
        cx, cz = sum(data["x"]) / length, sum(data["z"]) / length
        for c in find([data], length):
            self.assertGreater((c["x"] - cx) * c["ox"] + (c["z"] - cz) * c["oz"], 0)

    def test_two_tight_points_in_one_bend_are_two_corners(self):
        data, length = drive([(300, 0), (50, -80), (80, -15), (50, -80), (300, 0), (60, -185), (100, 0)])
        self.assertEqual(len(find([data], length)), 3)

    def test_one_drivers_swerve_is_not_a_corner(self):
        clean, length = drive(SQUARE)
        swerve, _ = drive([(200, 0), (60, -90), (150, 0), (25, 40), (25, -40), (200, 0)] + SQUARE[3:])
        self.assertGreater(len(find([swerve], length)), 4)
        self.assertEqual(len(find([clean, swerve, clean], length)), 4)


if __name__ == "__main__":
    unittest.main()
