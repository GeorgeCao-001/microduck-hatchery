"""不启动仿真也能运行的控制器基础检查。"""
import math
import unittest

import numpy as np

from microduck.follower import Follower


class FollowerTest(unittest.TestCase):
    def setUp(self):
        self.follower = Follower(fovy=55, distance=0.55)

    def test_lost_target_stops_and_resets_filter(self):
        self.follower.filtered = np.array([0.1, 0.0, 0.8])
        self.follower.speed_bias = 0.2
        v, w, angle = self.follower.command(None)
        self.assertEqual((v, w), (0.0, 0.0))
        self.assertTrue(math.isnan(angle))
        self.assertIsNone(self.follower.filtered)
        self.assertEqual(self.follower.speed_bias, 0.0)

    def test_target_at_desired_distance_keeps_still(self):
        v, w, angle = self.follower.command(np.array([0.0, 0.0, 0.55]))
        self.assertAlmostEqual(v, 0.0)
        self.assertAlmostEqual(w, 0.0)
        self.assertAlmostEqual(angle, 0.0)

    def test_target_on_right_produces_right_turn(self):
        _, w, angle = self.follower.command(np.array([0.1, 0.0, 0.55]))
        self.assertLess(angle, 0.0)
        self.assertLess(w, 0.0)


if __name__ == "__main__":
    unittest.main()
