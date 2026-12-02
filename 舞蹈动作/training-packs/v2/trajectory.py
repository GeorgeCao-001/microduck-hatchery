"""Read 50 Hz MicroDuck reference rollouts and restore their MuJoCo states."""
from pathlib import Path

import mujoco as mj
import numpy as np

ROOT = Path(__file__).resolve().parent
ACTION_ROOT = ROOT.parents[1] / 'actions'
ACTION_BY_CLIP = {
    'glitch': 'glitch',
    'kick_turn': 'kick_turn',
    'laugh_wide': 'laugh',
    'rebound_shuffle': 'rebound',
    'spin_freeze': 'spin',
    'turn': 'turn',
    'zigzag_wide': 'zigzag',
}

MODEL = ROOT / "model" / "microduck_dance.xml"
CLIPS = ('zigzag_wide', 'laugh_wide', 'spin_freeze', 'kick_turn', 'rebound_shuffle', 'glitch', 'turn')
STATE_SPEC = mj.mjtState.mjSTATE_INTEGRATION


class Reference:
    def __init__(self, clip):
        with np.load(ACTION_ROOT / ACTION_BY_CLIP[clip] / "v2" / f"{clip}.npz") as data:
            self.arrays = dict(data)
        self.fps = int(self.arrays["fps"])
        self.period = float(self.arrays["period_s"])
        self.time = self.arrays["time_s"]
        self.controls = self.arrays["ctrl_target_rad"]
        self.qpos = self.arrays["qpos"]
        self.qvel = self.arrays["qvel"]

    def index(self, seconds):
        return int(np.clip(np.rint(seconds * self.fps), 0, len(self.time) - 1))

    def sample(self, seconds):
        """Return the nearest recorded frame, including endpoint if selected."""
        i = self.index(seconds)
        fields = (
            "time_s", "phase", "stage_id", "qpos", "qvel", "ctrl_target_rad", "joint_pos_rad",
            "joint_vel_rad_s", "root_quat_wxyz", "root_xyz_m", "root_v_world_mps",
            "root_rpy_rad", "foot_site_xyz_m", "foot_contact", "command13",
            "jaw_open_rad", "head_nose_down_rad",
        )
        return {key: self.arrays[key][i] for key in fields}

    def restore(self, model, data, index=0):
        mj.mj_setState(model, data, self.arrays["integration_state"][index], STATE_SPEC)
        mj.mj_forward(model, data)


def load_model():
    return mj.MjModel.from_xml_path(str(MODEL))


class GroundContacts:
    def __init__(self, model):
        self.floor = model.geom("floor").id
        self.feet = {model.geom(f"{side}_foot_collision").id: i
                     for i, side in enumerate(("left", "right"))}

    def read(self, data):
        feet = np.zeros(2, dtype=bool)
        other = False
        for c in data.contact:
            g1, g2 = c.geom
            if g1 == self.floor or g2 == self.floor:
                robot_geom = g2 if g1 == self.floor else g1
                if robot_geom in self.feet:
                    feet[self.feet[robot_geom]] = True
                else:
                    other = True
        return feet, other
