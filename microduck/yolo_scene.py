"""两个带足球纹理的三维球体，供头部相机识别和选择。"""
import itertools
import math

import mujoco as mj
import numpy as np

from .scene import make_scene

OBJECT_CLASS = "sports ball"
OBJECT_HEIGHT = 0.15  # 球体直径（米）
DEFAULT_TARGET_SPEED = 0.10  # 沿世界 X 轴的前进速度（米/仿真秒）
BALL_NAMES = ("ball_left", "ball_right")
START_XY = ((.74, .02), (.83, -.16))


def _soccer_texture(size=96):
    """给球面分配 12 块黑色五边形和 20 块白色六边形，生成 OpenGL 立方体贴图。"""
    phi = (1 + math.sqrt(5)) / 2
    pentagons = np.array([np.roll([0, a, b * phi], k)
                          for a, b in itertools.product((-1, 1), repeat=2)
                          for k in range(3)])
    # 正二十面体的顶点、面的中心对应足球的五边形、六边形。
    hexagons = [np.mean(triangle, axis=0) for triangle in itertools.combinations(pentagons, 3)
                if all(np.isclose(np.linalg.norm(a - b), 2)
                       for a, b in itertools.combinations(triangle, 2))]
    centers = np.vstack([pentagons, hexagons])
    centers /= np.linalg.norm(centers, axis=1, keepdims=True)
    axis = 2 * (np.arange(size) + 0.5) / size - 1
    u, v = np.meshgrid(axis, axis)
    ones = np.ones_like(u)
    faces = [(ones, -v, -u), (-ones, -v, u), (u, ones, v),
             (u, -ones, -v), (u, -v, ones), (-u, -v, -ones)]
    colors = []
    for face in faces:
        scores = np.stack(face, axis=-1) @ centers.T
        panels = scores.argmax(axis=-1)
        strongest = np.partition(scores, -2, axis=-1)[..., -2:]
        seam = strongest[..., 1] - strongest[..., 0] < .006
        gray = np.where(panels < 12, 30, np.where(seam, 160, 245))
        colors.append(np.repeat(gray[..., None], 3, axis=-1))
    return np.vstack(colors).astype(np.uint8)


def _add_balls(spec):
    pixels = _soccer_texture()
    height, width, channels = pixels.shape
    spec.add_texture(name="soccer_panels", type=mj.mjtTexture.mjTEXTURE_CUBE,
                     height=height, width=width, nchannel=channels, data=pixels.ravel())
    material = spec.add_material(name="soccer", specular=.15, shininess=.2)
    material.textures[mj.mjtTextureRole.mjTEXROLE_RGB] = "soccer_panels"
    for name in BALL_NAMES:
        ball = spec.worldbody.add_body(name=name, mocap=True)
        ball.add_geom(type=mj.mjtGeom.mjGEOM_SPHERE, size=[OBJECT_HEIGHT / 2, 0, 0],
                      material="soccer", contype=0, conaffinity=0)


def make_yolo_scene():
    return make_scene(_add_balls)


class MovingObjects:
    """让两个球沿并排的缓弯轨迹滚动，随机种子决定弯道相位。"""

    def __init__(self, seed, speed=DEFAULT_TARGET_SPEED):
        self.phase = np.random.default_rng(seed).uniform(0, 2 * math.pi)
        self.positions_xy = np.array(START_XY)
        self.speed_scale = speed / DEFAULT_TARGET_SPEED

    def update(self, t, data):
        path_time = t * self.speed_scale
        dx = DEFAULT_TARGET_SPEED * path_time
        radius = OBJECT_HEIGHT / 2
        lateral_offset = .09 * (math.sin(.45 * path_time + self.phase) - math.sin(self.phase))
        for index, name in enumerate(BALL_NAMES):
            x, y = START_XY[index]
            self.positions_xy[index] = [x + dx, y + lateral_offset]
            body_id = data.model.body(name).mocapid.item()
            data.mocap_pos[body_id] = [*self.positions_xy[index], radius]
            half_angle = math.pi / 4 + index * math.pi / 10 + dx / (2 * radius)
            data.mocap_quat[body_id] = [math.cos(half_angle), 0, math.sin(half_angle), 0]
