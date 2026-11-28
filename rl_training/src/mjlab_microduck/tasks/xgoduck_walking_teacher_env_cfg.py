"""Walking-teacher logging wrapper around the original XgoDuck velocity recipe."""
from copy import deepcopy
from dataclasses import dataclass, field, fields
import hashlib
import json
import math
import re
from pathlib import Path

from mjlab.rl import RslRlOnPolicyRunnerCfg
from mjlab.managers import RewardTermCfg, TerminationTermCfg
from . import mdp
from mjlab_microduck.frozen_config import restore_frozen, _ordered, parent_mapping_orders, build_resume_config
from .xgoduck_velocity_env_cfg import XgoduckRlCfg, make_xgoduck_velocity_env_cfg

WORKSPACE = Path(__file__).resolve().parents[3]
SOURCE_RUN = WORKSPACE / 'logs/rsl_rl/xgoduck_velocity/2026-10-10_11-19-40_czq_xgoduck_luwu_4096env_10000iter_gpu1'
SOURCE_CHECKPOINT = SOURCE_RUN / 'model_3000.pt'
SOURCE_SHA256 = '0be566279bf3f60350286e79372340fd049462757637b1d798cbcc6e0796e5fb'
TASK_ID = 'Mjlab-Velocity-Flat-XgoDuck-Teacher'
CATEGORIES = ('standing', 'forward', 'backward', 'lateral', 'turn_in_place',
              'forward_turn', 'backward_turn', 'combined')
WINDOW_REWARD = dict(command_name='twist',window_s=1.,relative_std=.5,heading_std_deg=20.,
                     min_command=.05,pure_translation_scale=3.)
CORRIDOR = dict(command_name='twist',half_width_m=.10,transition_m=.11,min_command=.05,
                cost_mode='exponential')
CORRIDOR_TERMINATION = dict(reward_name='pure_translation_corridor',max_penalty_per_s=100.)
EVALUATION = dict(interval=2000, num_envs=64, seeds=[1042,1043,1044,1045],
                  episode_s=8., transient_s=1., forward_max=.50,
                  backward_max=.40, lateral_max=.30, yaw_max=1.)


def source_config():
    manifest = json.loads((SOURCE_RUN/'manifest.json').read_text())
    raw = (SOURCE_RUN/manifest['config']['effective_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != manifest['config']['effective_sha256']:
        raise ValueError('Walking source config hash mismatch')
    payload = json.loads(raw)
    return payload, parent_mapping_orders(payload, SOURCE_RUN)


def prepare_walking_resume(checkpoint):
    """Describe the confirmed source; weights and Adam are loaded by native runner.load."""
    import torch
    checkpoint = Path(checkpoint).expanduser().resolve(strict=True)
    if not checkpoint.is_relative_to(WORKSPACE/'logs/rsl_rl'):
        raise ValueError('Walking resume must use this workspace\'s checkpoints')
    digest = hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    manifest = json.loads((checkpoint.parent/'manifest.json').read_text())
    raw=(checkpoint.parent/manifest['config']['effective_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest['config']['effective_sha256']:
        raise ValueError('Walking parent config hash mismatch')
    parent=json.loads(raw)
    inherit_parent=manifest['task_id']==TASK_ID
    if not inherit_parent and digest!=SOURCE_SHA256:
        raise ValueError('Use the original model_3000 or a native checkpoint of this walking teacher')
    loaded = torch.load(checkpoint,map_location='cpu',weights_only=False)
    if any(key not in loaded for key in ('actor_state_dict','critic_state_dict','optimizer_state_dict','iter')):
        raise ValueError('Walking checkpoint lacks native learner state')
    if checkpoint.name!=f"model_{loaded['iter']}.pt" or parent['agent']['algorithm']['class_name']!='PPO':
        raise ValueError('Walking checkpoint identity or algorithm mismatch')
    optimizer = loaded['optimizer_state_dict']
    rates = {float(group['lr']) for group in optimizer['param_groups']}
    if len(rates)!=1 or not all(math.isfinite(rate) and rate>0 for rate in rates):
        raise ValueError('Expected one finite native PPO learning rate')
    initialization = dict(mode='walking_full_resume',checkpoint=str(checkpoint),
        checkpoint_sha256=digest,checkpoint_iteration=loaded['iter'],iteration_start=loaded['iter']+1,
        parent_run_id=manifest['run_id'],parent_task_id=manifest['task_id'],
        actor_observation_normalization='loaded with actor',critic='loaded',optimizer='loaded',
        learning_rate_start=rates.pop(),
        common_step_counter_start=(loaded.get('infos') or {}).get('env_state',{}).get('common_step_counter',0),
        course_iteration_start=loaded['iter'],
        initial_episode_length_randomization=parent['runtime'].get('initial_episode_length_randomization',True),
        inherit_parent_config=inherit_parent,parent_effective_config_sha256=manifest['config']['effective_sha256'],
        physical_state='fresh episodes')
    return loaded,initialization,parent


def configure_walking_resume(cfg,initialization,parent=None):
    if initialization.get('inherit_parent_config'):
        window=deepcopy(cfg.env.rewards['window_displacement_tracking'])
        corridor=deepcopy(cfg.env.rewards['pure_translation_corridor'])
        corridor_stop=deepcopy(cfg.env.terminations['corridor_penalty_limit'])
        cfg,_=build_resume_config(cfg,parent,iterations=cfg.agent.max_iterations,
            run_name=cfg.agent.run_name,quiet_tail_s=None,
            source_run_dir=Path(initialization['checkpoint']).parent)
        # Apply only the requested rollback to the complete parent config.
        cfg.env.rewards['window_displacement_tracking']=window
        cfg.env.rewards.pop('initial_heading_drift',None)
        cfg.env.rewards['pure_translation_corridor']=corridor
        cfg.env.terminations['corridor_penalty_limit']=corridor_stop
        cfg.agent.load_checkpoint='^'+re.escape(Path(initialization['checkpoint']).name)+'$'
    # Native PPO.load restores Adam groups, but not PPO.learning_rate. Set its
    # constructor value too, so the adaptive schedule continues from the saved rate.
    cfg.agent.algorithm.learning_rate = initialization['learning_rate_start']
    return cfg


@dataclass
class WalkingTeacherRunnerCfg(RslRlOnPolicyRunnerCfg):
    evaluation_cfg: dict = field(default_factory=lambda: deepcopy(EVALUATION))


_source, _orders = source_config()
_agent = restore_frozen(XgoduckRlCfg, _ordered(_source['agent'], _orders, '/agent'))
WalkingTeacherRlCfg = WalkingTeacherRunnerCfg(**{f.name:getattr(_agent,f.name) for f in fields(_agent)})
WalkingTeacherRlCfg.experiment_name = 'xgoduck_walking_teacher'
WalkingTeacherRlCfg.run_name = 'xgoduck_walking_teacher'
WalkingTeacherRlCfg.max_iterations = 4000
WalkingTeacherRlCfg.algorithm.class_name = 'PPO'


def make_walking_teacher_env_cfg(play=False):
    # Use the original task factory for types; the source run supplies exact
    # ordinary training values and semantic observation/event ordering.
    cfg=(make_xgoduck_velocity_env_cfg(play=True) if play else
         restore_frozen(make_xgoduck_velocity_env_cfg(play=False),
                        _ordered(_source['env'],_orders,'/env')))
    cfg.rewards['window_displacement_tracking']=RewardTermCfg(
        func=mdp.WindowDisplacementReward,weight=.5,params=deepcopy(WINDOW_REWARD))
    cfg.rewards.pop('initial_heading_drift',None)
    cfg.rewards['pure_translation_corridor']=RewardTermCfg(
        func=mdp.PureTranslationCorridorPenalty,weight=-5.,params=deepcopy(CORRIDOR))
    cfg.terminations['corridor_penalty_limit']=TerminationTermCfg(
        func=mdp.corridor_penalty_limit,time_out=False,params=deepcopy(CORRIDOR_TERMINATION))
    return cfg
