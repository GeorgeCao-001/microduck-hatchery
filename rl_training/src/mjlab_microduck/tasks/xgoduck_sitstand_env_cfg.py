"""Native commanded sit/stand recipe on the existing XgoDuck contact model."""
from dataclasses import replace

from mjlab_microduck.robot.xgoduck_constants import (
    XGODUCK_STANDUP_ROBOT_CFG, XGODUCK_STAND_Z, XGODUCK_SIT_Z,
)
from .microduck_sitstand_env_cfg import (
    MicroduckSitStandRlCfg, make_microduck_sitstand_env_cfg,
    SIT_Z, STAND_Z, SIT_UPRIGHT_Z, STAND_UPRIGHT_Z,
)

TASK_ID = 'Mjlab-SitStand-Flat-XgoDuck'
XgoduckSitStandRlCfg = replace(
    MicroduckSitStandRlCfg,
    algorithm=replace(MicroduckSitStandRlCfg.algorithm, class_name='PPO'),
    logger='tensorboard', upload_model=False,
    experiment_name='xgoduck_sitstand', run_name='czq_xgoduck_sitstand',
    max_iterations=10_000,
)


def make_xgoduck_sitstand_env_cfg(play=False):
    cfg = make_microduck_sitstand_env_cfg(play=play, rough=False)
    cfg.scene.entities = {'robot': XGODUCK_STANDUP_ROBOT_CFG}
    for reward in cfg.rewards.values():
        if 'sit_z' in reward.params:
            reward.params['sit_z'] = XGODUCK_SIT_Z
        if 'stand_z' in reward.params:
            reward.params['stand_z'] = XGODUCK_STAND_Z
    cfg.rewards['rise_bootstrap'].params['max_height'] = XGODUCK_STAND_Z + .01
    cfg.rewards['upright_while_tall'].params.update(
        height_low=XGODUCK_SIT_Z + SIT_UPRIGHT_Z - SIT_Z,
        height_high=XGODUCK_STAND_Z + STAND_UPRIGHT_Z - STAND_Z,
    )
    cfg.commands['twist'].sit_z = XGODUCK_SIT_Z
    cfg.commands['twist'].stand_z = XGODUCK_STAND_Z
    cfg.events['reset_base'].params['pose_range']['z'] = (
        XGODUCK_STAND_Z - .005, XGODUCK_STAND_Z + .005,
    )
    cfg.events['set_ground_state'].params.update(
        sitting_z_min=XGODUCK_SIT_Z, sitting_z_max=XGODUCK_SIT_Z + .015,
        standing_z_min=XGODUCK_STAND_Z - .005,
        standing_z_max=XGODUCK_STAND_Z + .005,
    )
    return cfg
