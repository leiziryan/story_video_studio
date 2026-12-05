import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from camera_motion import CameraMotionError, camera_state  # noqa: E402


class CameraStateTests(unittest.TestCase):
    def setUp(self):
        self.width = 2160
        self.height = 3840

    def test_zoom_in_is_monotonic_and_centered(self):
        states = [
            camera_state("zoom_in", 1.1, i / 60, self.width, self.height)
            for i in range(61)
        ]
        zooms = [state[0] for state in states]
        self.assertAlmostEqual(zooms[0], 1.0)
        self.assertAlmostEqual(zooms[-1], 1.1)
        self.assertTrue(all(a <= b for a, b in zip(zooms, zooms[1:])))
        self.assertTrue(all(state[1:] == (self.width / 2, self.height / 2) for state in states))

    def test_pan_directions_are_monotonic(self):
        cases = {
            "pan_left": (1, -1),
            "pan_right": (1, 1),
            "pan_up": (2, -1),
            "pan_down": (2, 1),
        }
        for motion, (axis, direction) in cases.items():
            values = [
                camera_state(motion, 1.1, i / 60, self.width, self.height)[axis]
                for i in range(61)
            ]
            diffs = [b - a for a, b in zip(values, values[1:])]
            self.assertTrue(all(d * direction >= -1e-6 for d in diffs), motion)
            self.assertGreater(abs(values[-1] - values[0]), 1.0, motion)

    def test_smootherstep_has_near_zero_endpoint_velocity(self):
        x0 = camera_state("pan_right", 1.1, 0.0, self.width, self.height)[1]
        x1 = camera_state("pan_right", 1.1, 1 / 100, self.width, self.height)[1]
        x49 = camera_state("pan_right", 1.1, 49 / 100, self.width, self.height)[1]
        x50 = camera_state("pan_right", 1.1, 50 / 100, self.width, self.height)[1]
        x99 = camera_state("pan_right", 1.1, 99 / 100, self.width, self.height)[1]
        x100 = camera_state("pan_right", 1.1, 1.0, self.width, self.height)[1]
        self.assertLess(abs(x1 - x0), abs(x50 - x49))
        self.assertLess(abs(x100 - x99), abs(x50 - x49))

    def test_pan_requires_zoom_margin(self):
        with self.assertRaises(CameraMotionError):
            camera_state("pan_left", 1.0, 0.5, self.width, self.height)


if __name__ == "__main__":
    unittest.main()
