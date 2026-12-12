"""验证同类目标的选择、遮挡和显式切换。"""
import unittest

from microduck.yolo_tracking import TargetLock, Track


def ball(track_id, x1, x2):
    return Track(track_id=track_id, class_id=32, class_name="sports ball",
                 xyxy=(x1, 50, x2, 90), confidence=0.9)


class TargetLockTest(unittest.TestCase):
    def setUp(self):
        self.left = ball(8, 40, 80)
        self.middle = ball(2, 190, 240)
        self.right = ball(5, 310, 370)
        self.tracks = [self.right, self.left, self.middle]

    def test_initial_selection_uses_image_position(self):
        for rule, expected in [("leftmost", 8), ("center", 2), ("rightmost", 5)]:
            with self.subTest(rule=rule):
                lock = TargetLock(selection=rule)
                self.assertIsNone(lock.update([], 480))
                self.assertEqual(lock.update(self.tracks, 480).track_id, expected)

    def test_crossing_occlusion_and_return_with_same_id(self):
        lock = TargetLock(selection="leftmost")
        lock.update(self.tracks, 480)
        moved = ball(8, 360, 400)
        self.assertEqual(lock.update([self.middle, moved], 480), moved)
        self.assertIsNone(lock.update([self.middle, ball(99, 360, 400)], 480))
        self.assertEqual(lock.locked_id, 8)
        self.assertEqual(lock.update([moved, self.middle], 480), moved)

    def test_explicit_id_waits_for_that_track(self):
        lock = TargetLock(track_id=5)
        self.assertIsNone(lock.update([self.middle], 480))
        self.assertEqual(lock.update(self.tracks, 480), self.right)

    def test_click_selects_and_switches_explicitly(self):
        lock = TargetLock(selection="click")
        self.assertIsNone(lock.update(self.tracks, 480))
        lock.pick_at(self.tracks, 60, 65)
        self.assertEqual(lock.update(self.tracks, 480), self.left)
        lock.pick_at(self.tracks, 470, 300)
        self.assertEqual(lock.update(self.tracks, 480), self.left)
        lock.pick_at(self.tracks, 340, 65)
        self.assertEqual(lock.update(self.tracks, 480), self.right)
