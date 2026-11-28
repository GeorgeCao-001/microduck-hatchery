"""Flat walking with the manufacturer's HD1910 M6 actuator model."""

from dataclasses import replace

from mjlab_microduck.robot.feetch_constants import FEETCH_WALK_ROBOT_CFG
from .xgoduck_velocity_env_cfg import XgoduckRlCfg, make_xgoduck_velocity_env_cfg

FeetchRlCfg = replace(
    XgoduckRlCfg,
    experiment_name="feetch_velocity",
    run_name="feetch_hd1910",
)


def make_feetch_velocity_env_cfg(play=False):
    cfg = make_xgoduck_velocity_env_cfg(play=play)
    cfg.scene.entities = {"robot": FEETCH_WALK_ROBOT_CFG}
    return cfg
