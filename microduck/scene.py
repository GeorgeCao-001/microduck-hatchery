"""搭建小鸭、头部相机和 ArUco 标记所在的 MuJoCo 场景。"""
import cv2
import mujoco as mj
import numpy as np

from vendor.microduck_runtime.scripts.infer_policy import PolicyInference

from .config import ARUCO_DICT, CONTROL_DT, SCENE_PATH, TAG_EDGE, TAG_ID, VENDOR_DIR


def _add_aruco(spec):
    board = spec.worldbody.add_body(name="aruco", mocap=True)

    def box(pos, size, shade):
        board.add_geom(type=mj.mjtGeom.mjGEOM_BOX, pos=pos, size=size,
                       rgba=[shade, shade, shade, 1], contype=0, conaffinity=0)

    # 用白色底板和黑色小方块拼出 ArUco 图案。
    pattern = cv2.aruco.generateImageMarker(ARUCO_DICT, TAG_ID, 6)
    cell = TAG_EDGE / 6
    box([0.002, 0, 0], [0.002, TAG_EDGE * 0.65, TAG_EDGE * 0.65], 1)
    for row, col in zip(*np.where(pattern == 0)):
        box([-0.00025, (2.5-col)*cell, (2.5-row)*cell],
            [0.00025, cell/2, cell/2], 0.015)


def make_scene(add_targets=_add_aruco):
    """创建小鸭、指定的仿真目标、相机和行走策略。"""
    spec = mj.MjSpec.from_file(str(SCENE_PATH))
    spec.delete(spec.body("ball"))
    add_targets(spec)
    model = spec.compile()
    model.opt.timestep = CONTROL_DT / 4
    data = mj.MjData(model)
    policy = PolicyInference(model, data, str(VENDOR_DIR / "alpha_walking.onnx"),
                             standing_onnx_path=str(VENDOR_DIR / "alpha_stand.onnx"),
                             new_cmd_obs=True, use_projected_gravity=True)
    data.joint("trunk_base_freejoint").qpos[2] = 0.125
    data.qpos[policy.joint_qpos_indices] = policy.default_pose
    data.ctrl[:] = policy.default_pose
    mj.mj_forward(model, data)

    # 保留上游相机光心，让镜头朝向正前方并刚性跟随头部。
    cam = model.camera("head_camera")
    head_rotation = data.xmat[model.cam_bodyid[cam.id]].reshape(3, 3)
    neutral_camera = np.array([[0., 0, -1], [-1., 0, 0], [0., 1, 0]])
    mj.mju_mat2Quat(cam.quat, (head_rotation.T @ neutral_camera).flatten())
    cam.fovy[:] = 55
    mj.mj_forward(model, data)
    return model, data, policy
