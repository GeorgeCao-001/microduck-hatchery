"""从相机图像估计标记位置，并计算小鸭的前进和转向指令。"""
import math

import cv2
import numpy as np

from .config import ARUCO_DICT, CONTROL_DT, IMAGE_HEIGHT, IMAGE_WIDTH, TAG_EDGE, TAG_ID, VISION_STEPS


class FollowController:
    """用头部相机坐标系中的目标位置控制前进和转向。"""

    def __init__(self, fovy, distance, vision_steps=VISION_STEPS):
        f = IMAGE_HEIGHT / (2 * math.tan(math.radians(fovy) / 2))
        self.K = np.array([[f, 0, (IMAGE_WIDTH-1)/2],
                           [0, f, (IMAGE_HEIGHT-1)/2],
                           [0, 0, 1.]])
        self.distance = distance
        self.vision_dt = vision_steps * CONTROL_DT
        self.speed_bias = 0.
        self.filtered = None

    def command(self, position):
        """根据目标位置计算线速度 v、偏航角速度 w 和相对方位角。"""
        if position is None:
            self.filtered = None
            self.speed_bias = 0.
            return 0., 0., float("nan")

        # 低通滤波减小检测结果抖动；距离环使用 PI，方向环使用 P。
        self.filtered = (position if self.filtered is None else
                         0.5 * self.filtered + 0.5 * position)
        x, _, z = self.filtered
        angle = math.atan2(-x, z)  # 图像右侧是机体右侧，正偏航表示向左转。
        error = math.hypot(x, z) - self.distance
        raw = 2.5 * error + self.speed_bias
        # 只在未饱和或误差能解除饱和时积分，避免积分越积越大。
        if (-0.15 < raw < 0.30 or (raw >= 0.30 and error < 0)
                or (raw <= -0.15 and error > 0)):
            self.speed_bias += 0.9 * error * self.vision_dt
        v = np.clip(2.5 * error + self.speed_bias, -0.15, 0.30)
        return v * math.cos(angle), np.clip(3.2 * angle, -1.5, 1.5), angle


class Follower(FollowController):
    """从 ArUco 图像估计标记位置。"""

    def __init__(self, fovy, distance):
        super().__init__(fovy, distance)
        params = cv2.aruco.DetectorParameters()
        params.cornerRefinementMethod = cv2.aruco.CORNER_REFINE_SUBPIX
        self.detector = cv2.aruco.ArucoDetector(ARUCO_DICT, params)
        self.square = TAG_EDGE/2 * np.array(
            [[-1, 1, 0], [1, 1, 0], [1, -1, 0], [-1, -1, 0.]])

    def observe(self, rgb):
        """识别 ID 7 的标记，返回它在相机坐标系中的位置和角点。"""
        corners, ids, _ = self.detector.detectMarkers(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
        if ids is not None and TAG_ID in ids:
            pixels = corners[np.flatnonzero(ids.ravel() == TAG_ID)[0]]
            ok, _, tvec = cv2.solvePnP(self.square, pixels, self.K, None,
                                       flags=cv2.SOLVEPNP_IPPE_SQUARE)
            if ok and np.isfinite(tvec).all() and tvec[2, 0] > 0:
                return tvec.ravel(), pixels
        return None, None
