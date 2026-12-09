"""控制仿真中 ArUco 标记的移动方式。"""
import math

import numpy as np

from .config import CONTROL_DT


class MovingBoard:
    """让标记平滑地前进、转向，供小鸭追踪。"""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.xy = np.array([0.89, 0.08])
        self.heading = 0.
        self.speed = 0.075
        self.next_change = 0.

    def update(self, t, data):
        """根据仿真时间更新标记位置。"""
        if t >= self.next_change:
            self.goal_heading = self.rng.uniform(-0.85, 0.85)
            self.goal_speed = self.rng.uniform(0.05, 0.10)
            self.next_change = t + self.rng.uniform(1.5, 4)
        self.heading += (self.goal_heading - self.heading) * CONTROL_DT
        self.speed += (self.goal_speed - self.speed) * CONTROL_DT
        self.xy += self.speed * CONTROL_DT * np.array(
            [math.cos(self.heading), math.sin(self.heading)])
        data.mocap_pos[0] = [*self.xy, 0.245]
