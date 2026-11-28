"""Frozen Flamingo recipe on XgoDuck, with explicit local home-shape rewards."""
from copy import deepcopy
import json
from pathlib import Path

from mjlab_microduck.frozen_config import json_config, restore_frozen
from mjlab_microduck.robot.xgoduck_constants import (
    XGODUCK_STANDUP_ROBOT_CFG, XGODUCK_STAND_Z,
)
from .microduck_sitstand_env_cfg import make_microduck_sitstand_env_cfg, MicroduckSitStandRlCfg
from .flamingo_mdp import FlamingoCommandCfg

TASK_ID = 'Mjlab-FlamingoCycleGentle-Flat-XgoDuck'
_ROOT = Path(__file__).resolve().parents[3]
SOURCE_CONFIG = _ROOT/'references/flamingo_cycle_gentle/training-config.json'
GEOMETRY_FILE = Path(__file__).with_name('flamingo_xgoduck_geometry.json')
GEOMETRY = json.loads(GEOMETRY_FILE.read_text())


def _code_paths(value):
    if isinstance(value, dict):
        if set(value) == {'callable'}:
            name = value['callable']
            for module in ('flamingo_mdp', 'flamingo_standing'):
                if name.startswith(module+'.'):
                    return {'callable': 'mjlab_microduck.tasks.'+name}
        return {k: _code_paths(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_code_paths(v) for v in value]
    return value


def make_xgoduck_flamingo_env_cfg(play=False):
    # The template supplies types only. Every non-robot field comes from the
    # frozen source; no current sit/stand reward or curriculum is inherited.
    template = make_microduck_sitstand_env_cfg(play=False, rough=False)
    template.scene.entities = {'robot': deepcopy(XGODUCK_STANDUP_ROBOT_CFG)}
    template.commands['twist'] = FlamingoCommandCfg(
        resampling_time_range=(2.5, 5.), entity_name='robot',
        ranges=deepcopy(template.commands['twist'].ranges),
    )
    data = _code_paths(json.loads(SOURCE_CONFIG.read_text())['full']['env'])
    data['scene']['entities']['robot'] = json_config(template.scene.entities['robot'])
    # The exporter stored the enum's type rather than its member. Reuse the
    # native viewer origin; this is display-only and has no policy effect.
    if isinstance(data['viewer']['origin_type'], dict):
        data['viewer']['origin_type'] = json_config(template.viewer.origin_type)
    cfg = restore_frozen(template, data)
    right, left = GEOMETRY['sides']['right'], GEOMETRY['sides']['left']
    pose_params = cfg.rewards['pose_track'].params
    pose_params.update(pose_right=right['pose'], pose_left=left['pose'])
    cfg.rewards['gravity_track'].params.update(
        gravity_right=right['gravity'], gravity_left=left['gravity'])
    spawn = cfg.events['set_flamingo_cycle_state'].params
    spawn.update(
        pose_right=right['pose'], pose_left=left['pose'],
        base_roll=(right['roll']-left['roll'])/2.,
        base_pitch=(right['pitch']+left['pitch'])/2.,
        z_min=(right['z_min']+left['z_min'])/2.,
        z_max=(right['z_max']+left['z_max'])/2.,
        standing_z_min=XGODUCK_STAND_Z-.005,
        standing_z_max=XGODUCK_STAND_Z+.005,
    )
    cfg.events['reset_base'].params['pose_range']['z'] = (
        XGODUCK_STAND_Z-.005, XGODUCK_STAND_Z+.005)
    for name in ('commanded_support', 'stand_height', 'stand_footprint'):
        cfg.rewards[name].params.update(
            reference_xy=GEOMETRY['reference_xy'],
            reference_height=GEOMETRY['reference_height'])
    if play:
        cfg.scene.num_envs = 1
    return cfg


XgoduckFlamingoRlCfg = restore_frozen(
    MicroduckSitStandRlCfg,
    json.loads(SOURCE_CONFIG.read_text())['full']['agent'],
)
XgoduckFlamingoRlCfg.experiment_name = 'xgoduck_flamingo_cycle_gentle'
XgoduckFlamingoRlCfg.run_name = 'czq_xgoduck_flamingo_cycle_gentle'
XgoduckFlamingoRlCfg.upload_model = False
XgoduckFlamingoRlCfg.max_iterations = 10_000
