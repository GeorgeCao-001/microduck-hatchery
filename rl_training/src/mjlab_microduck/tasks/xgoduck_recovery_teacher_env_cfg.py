"""Separate XgoDuck recovery teacher with a specialist-first training pipeline.

Timed early stages, success-gated later stages, and collision-clear pose samples
are local adaptations. Reference provenance is kept in the separate source archive.
"""

from dataclasses import replace
import math
from pathlib import Path

from mjlab.envs.mdp import push_by_setting_velocity
from mjlab.managers import CurriculumTermCfg, EventTermCfg, MetricsTermCfg
from mjlab.managers.scene_entity_config import SceneEntityCfg
from mjlab_microduck.robot.xgoduck_constants import (
    XGODUCK_STANDUP_ROBOT_CFG, XGODUCK_STAND_Z, XGODUCK_SIT_Z,
)
from . import mdp
from .microduck_standup_env_cfg import make_microduck_standup_env_cfg, MicroduckStandUpRlCfg

REFERENCE_COMMIT = "94328f5b43c8ac825c90f0e564e7d1b926cd770d"
RESET_CATALOG = Path(__file__).resolve().parents[1] / "robot/xgoduck/recovery_reset_catalog.json"
SUCCESS_HEIGHT = XGODUCK_STAND_Z - .019
SUCCESS_PARAMS = {"height": SUCCESS_HEIGHT, "tilt_deg": 20., "hold_s": 1., "foot_force_min": .2}
STEPS_PER_ITERATION = 24
RECIPE_VERSION = "2026-10-12-timed-early-success-late-pose-push"

# [standing, sitting, front, back-left, back-right, flat-back]. Back angles
# rotate about the horizontal spine. 90 degrees is side-facing, 0 is flat back.
RECOVERY_STAGES = [
    {"probabilities": [.40,.40,.20,0.,0.,0.], "back_min_deg": 60,
     "progression": "iterations", "duration_iterations": 2000,
     "thresholds": [0.,0.,0.,0.,0.,0.]},
    {"probabilities": [.20,.25,.35,.10,.10,0.], "back_min_deg": 60,
     "progression": "iterations", "duration_iterations": 2000,
     "thresholds": [0.,0.,0.,0.,0.,0.]},
    {"probabilities": [.15,.20,.30,.175,.175,0.], "back_min_deg": 30,
     "progression": "success", "required_windows": 2,
     "thresholds": [.70,.60,.50,.45,.45,0.]},
    {"probabilities": [.15,.20,.30,.125,.125,.10], "back_min_deg": 15,
     "progression": "success", "required_windows": 2,
     "thresholds": [.85,.75,.70,.65,.65,.60]},
    {"probabilities": [.15,.20,.25,.125,.125,.15], "back_min_deg": 15,
     "progression": "success", "required_windows": 3,
     "thresholds": [.95,.85,.85,.85,.85,.85]},
]

# Mixture of exact HOME commands (30%) and independent uniform posture targets.
# Head deltas: neck pitch, head pitch/yaw/roll. Body deltas: x/y/z/roll/pitch/yaw.
for stage, head, dz, body_deg, push in zip(
    RECOVERY_STAGES,
    ((.06,.08,.12,.04), (.08,.10,.18,.05), (.12,.15,.25,.08),
     (.18,.20,.35,.10), (.22,.25,.45,.12)),
    ((-.003,.003), (-.004,.003), (-.006,.004), (-.009,.005), (-.012,.006)),
    (3.,4.,6.,8.,10.),
    (.04,.06,.10,.14,.18),
    strict=True,
):
    angle = math.radians(body_deg)
    stage["head_ranges"] = tuple((-limit,limit) for limit in head)
    stage["body_ranges"] = ((0.,0.), (0.,0.), dz, (-angle,angle), (-angle,angle), (0.,0.))
    stage["zero_command_prob"] = .30
    stage["push_velocity"] = push
    stage["domain_randomization"] = {
        "trunk_com_range": .003, "head_com_range": .003,
        "friction_scale_range": (.9,1.1), "armature_scale_range": (.9,1.1),
    }
RECOVERY_STAGES[4]["domain_randomization"] = {
    "trunk_com_range": .006, "head_com_range": .005,
    "friction_scale_range": (.85,1.15), "armature_scale_range": (.85,1.15),
}

XgoduckRecoveryTeacherRlCfg = replace(
    MicroduckStandUpRlCfg, logger="tensorboard", upload_model=False,
    experiment_name="xgoduck_recovery_teacher", run_name="czq_xgoduck_recovery_teacher",
    max_iterations=10_000,
)


def make_xgoduck_recovery_teacher_env_cfg(play=False):
    cfg = make_microduck_standup_env_cfg(play=play, rough=False)
    cfg.scene.entities = {"robot": XGODUCK_STANDUP_ROBOT_CFG}
    cfg.sim.nconmax = max(cfg.sim.nconmax or 0, 200)
    # Recovery has zero velocity targets, but varied head/body posture targets.
    twist = cfg.commands["twist"]
    twist.ranges.lin_vel_x = twist.ranges.lin_vel_y = twist.ranges.ang_vel_z = (0.,0.)
    twist.rel_forward_envs = twist.rel_world_envs = twist.init_velocity_prob = 0.
    initial_stage = RECOVERY_STAGES[-1 if play else 0]
    for name, key in (("head_pose","head_ranges"), ("body_pose","body_ranges")):
        cfg.commands[name].ranges = initial_stage[key]
        cfg.commands[name].zero_command_prob = initial_stage["zero_command_prob"]
    cfg.curriculum.clear()
    # All absolute dimensions belong to XgoDuck, not the original MicroDuck.
    for name in ("height_stand","height_stand_sharp","height_stand_l1","standing_composite"):
        cfg.rewards[name].params["target_height"] = XGODUCK_STAND_Z
    cfg.rewards["upright_sharp"].params.update(height_low=XGODUCK_SIT_Z, height_high=XGODUCK_STAND_Z)
    cfg.rewards["com_upward_velocity"].params["max_height"] = XGODUCK_STAND_Z+.01
    for name in ("arrival_damping","head_pose_bias"):
        params = cfg.rewards[name].params
        params["height_low" if name=="arrival_damping" else "gate_height_low"] = SUCCESS_HEIGHT-.01
        params["height_high" if name=="arrival_damping" else "gate_height_high"] = SUCCESS_HEIGHT+.005
    cfg.rewards["head_pose_tracking"].func = mdp.recovery_teacher_head_tracking
    cfg.rewards["head_pose_tracking"].params.update(height_low=SUCCESS_HEIGHT-.01,height_high=SUCCESS_HEIGHT+.005)
    cfg.rewards["head_pose_tracking"].weight = .25
    body_tracking = cfg.rewards["body_pose_tracking"]
    body_tracking.func = mdp.recovery_teacher_body_tracking
    body_tracking.weight = .5
    body_tracking.params.update(
        nominal_height=XGODUCK_STAND_Z, height_low=SUCCESS_HEIGHT-.01,
        height_high=SUCCESS_HEIGHT+.005,
        feet_cfg=SceneEntityCfg("robot", site_names=("left_foot","right_foot")),
    )
    cfg.rewards["body_ang_vel"].weight = -.025
    cfg.events.pop("push_by_setting_velocity", None)
    # Small horizontal velocity increments from stage 0; no vertical assistance.
    push = initial_stage["push_velocity"]
    cfg.events["push_robot"] = EventTermCfg(
        func=push_by_setting_velocity, mode="interval", interval_range_s=(2.5,4.5),
        params={"velocity_range":{"x":(-push,push),"y":(-push,push)}},
    )
    cfg.events["set_ground_state"] = EventTermCfg(
        func=mdp.recovery_teacher_reset, mode="reset",
        params={"catalog_path": str(RESET_CATALOG), "stages": RECOVERY_STAGES,
                "play": play},
    )
    cfg.curriculum["recovery_teacher"] = CurriculumTermCfg(
        func=mdp.recovery_teacher_curriculum,
        params={"stages": RECOVERY_STAGES, "window_steps":100*24,
                "min_stage_steps":200*24, "min_episodes":256,
                "required_windows":2, "steps_per_iteration":STEPS_PER_ITERATION,
                "play":play},
    )
    cfg.metrics["recovery_teacher_success"] = MetricsTermCfg(
        func=mdp.recovery_teacher_success_metric, params=SUCCESS_PARAMS, reduce="last",
    )
    return cfg
