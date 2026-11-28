"""LuwuDynamics flat velocity profile, adapted to the clean-czq framework.

Model, HOME pose, spawn height, noise, rewards, and RL logging settings follow
xgoduck_rl commit 326d77a1122870bdefa2c36403937502c958e69c.
"""

from dataclasses import replace

from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab_microduck.robot.xgoduck_constants import XGODUCK_STAND_Z, XGODUCK_WALK_ROBOT_CFG
from .microduck_velocity_env_cfg import MicroduckRlCfg, make_microduck_velocity_env_cfg

XgoduckRlCfg = replace(
    MicroduckRlCfg,
    logger="tensorboard",
    experiment_name="xgoduck_velocity",
    run_name="xgoduck",
    upload_model=False,
)


def make_xgoduck_velocity_env_cfg(play: bool = False) -> ManagerBasedRlEnvCfg:
    cfg = make_microduck_velocity_env_cfg(play=play, rough=False)
    cfg.scene.entities = {"robot": XGODUCK_WALK_ROBOT_CFG}
    return apply_xgoduck_velocity_profile(cfg)


def apply_xgoduck_velocity_profile(cfg):
    """Apply the Luwu walking profile without choosing a collision model."""
    cfg.events["reset_base"].params["pose_range"]["z"] = (
        XGODUCK_STAND_Z - 0.005,
        XGODUCK_STAND_Z + 0.005,
    )
    cfg.events["foot_friction"].params["ranges"] = (0.4, 1.5)
    if "push_robot" in cfg.events:
        cfg.events["push_robot"].params["velocity_range"] = {
            "x": (-0.2, 0.2),
            "y": (-0.2, 0.2),
        }
    actor = cfg.observations["actor"].terms
    actor["base_ang_vel"].noise.n_min = -0.06
    actor["base_ang_vel"].noise.n_max = 0.06
    actor["projected_gravity"].noise.n_min = -0.03
    actor["projected_gravity"].noise.n_max = 0.03
    actor["joint_pos"].noise.n_min = -0.01
    actor["joint_pos"].noise.n_max = 0.01
    cfg.rewards["pose"].weight = 1.3
    # Hip yaw inward stop is 0.22 rad.
    _std_s = dict(cfg.rewards["pose"].params["std_standing"])
    _std_w = dict(cfg.rewards["pose"].params["std_walking"])
    _std_r = dict(cfg.rewards["pose"].params["std_running"])
    _std_s[r".*hip_yaw.*"] = 0.05
    _std_w[r".*hip_yaw.*"] = 0.15
    _std_r[r".*hip_yaw.*"] = 0.25
    cfg.rewards["pose"].params["std_standing"] = _std_s
    cfg.rewards["pose"].params["std_walking"] = _std_w
    cfg.rewards["pose"].params["std_running"] = _std_r
    return cfg
