"""集中存放实验配置，避免在多个文件中重复修改数字。"""
from pathlib import Path

import cv2

ROOT_DIR = Path(__file__).resolve().parent.parent
VENDOR_DIR = ROOT_DIR / "vendor"
SCENE_PATH = VENDOR_DIR / "microduck_runtime/src/mjlab_microduck/robot/microduck/scene_ball.xml"

IMAGE_WIDTH, IMAGE_HEIGHT = 480, 360
TAG_ID = 7
TAG_EDGE = 0.12  # ArUco 标记黑色部分的边长，单位为米。
ARUCO_DICT = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)

CONTROL_DT = 0.02  # 每 0.02 秒进行一次控制，即 50 Hz。
VISION_STEPS = 4  # 每 4 个控制周期处理一帧图像，即 12.5 Hz。
YOLO_VISION_STEPS = 2  # 25 Hz，减小步态晃动时相邻检测框的位移。
