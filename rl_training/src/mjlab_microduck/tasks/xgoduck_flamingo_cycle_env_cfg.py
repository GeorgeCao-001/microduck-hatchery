# SPDX-License-Identifier: Apache-2.0
# Adapted from pollen-robotics/microduck_rl, commit 4757d6aed51ff059232a66cdb8a4ee3a77fa2ce8.
"""Standard Flamingo cycle and local XgoDuck geometry."""

from copy import deepcopy
import json
import math
from pathlib import Path

import torch

from mjlab.envs import ManagerBasedRlEnvCfg
from mjlab.managers import CurriculumTermCfg, EventTermCfg, MetricsTermCfg, RewardTermCfg
from mjlab.managers.scene_entity_config import SceneEntityCfg
from mjlab_microduck.robot.xgoduck_constants import XGODUCK_STAND_Z
from . import flamingo_mdp, mdp as microduck_mdp
from .xgoduck_flamingo_hold_env_cfg import (
    NUM_STEPS_PER_ENV, STANCE_SIDE_TILT_THRESHOLD, XgoduckFlamingoHoldRlCfg,
    make_xgoduck_flamingo_hold_env_cfg,
)

EPISODE_LENGTH_S = 10.0
POSTURE_DWELL_S = (2.5, 5.0)
RAMP_S = 1.5
FLAMINGO_PROB = 0.6
IN_POSE_PROB = 0.6
ZERO_SIDE_PROB = 0.5
MAX_PUSH = 0.15
MAX_ACTION_RATE_W = -0.5

GEOMETRY_FILE = Path(__file__).with_name("flamingo_cycle_low_lift_geometry.json")
GEOMETRY = json.loads(GEOMETRY_FILE.read_text())
RIGHT, LEFT = GEOMETRY["sides"]["right"], GEOMETRY["sides"]["left"]
FLAMINGO_POSE_RIGHT, FLAMINGO_POSE_LEFT = RIGHT["pose"], LEFT["pose"]
FLAMINGO_GRAVITY_RIGHT, FLAMINGO_GRAVITY_LEFT = RIGHT["gravity"], LEFT["gravity"]
FLAMINGO_BASE_ROLL = (RIGHT["roll"] - LEFT["roll"]) / 2
FLAMINGO_BASE_PITCH = (RIGHT["pitch"] + LEFT["pitch"]) / 2
FLAMINGO_Z = (RIGHT["z_min"] + LEFT["z_min"]) / 2
# Full clearance reward at the reference foot-site height measured above the floor.
SWING_CLEAR_TARGET_Z = (RIGHT["swing_height"] + LEFT["swing_height"]) / 2
MIN_SUPPORT_CLEARANCE_M = 0.03
SWING_OVERSHOOT_TOLERANCE_M = 0.015


def _lift_command_active(env, support_side=None):
    flag, side, _ = flamingo_mdp._fl_ctx(env, "twist")
    active = flag > 0.5
    if support_side is not None:
        active = active & (side == support_side)
    return active.float()


def _swing_clearance(env, command_name, left_cfg, right_cfg, sensor_name):
    flag, side, alpha = flamingo_mdp._fl_ctx(env, command_name)
    stance, swing_contact = flamingo_mdp._fl_feet_found(env, sensor_name, side)
    _, left, right = flamingo_mdp._fl_site_xyz(env, left_cfg, right_cfg)
    swing_z = left[:, 2].where(side > 0, right[:, 2]) - env.scene.terrain.env_origins[:, 2]
    supported_lift = (flag > 0.5) & (stance > 0.5) & (swing_contact < 0.5)
    return supported_lift, swing_z, alpha


def _lift_clear_active(env, left_cfg, right_cfg, sensor_name, support_side=None):
    supported_lift, swing_z, _ = _swing_clearance(env, "twist", left_cfg, right_cfg, sensor_name)
    active = supported_lift & (swing_z >= MIN_SUPPORT_CLEARANCE_M)
    if support_side is not None:
        _, side, _ = flamingo_mdp._fl_ctx(env, "twist")
        active = active & (side == support_side)
    return active.float()


def low_lift_clearance_reward(env, command_name, left_cfg, right_cfg, sensor_name, target, lo, hi):
    """Reward progress toward the approved height while holding single support."""
    supported_lift, swing_z, alpha = _swing_clearance(env, command_name, left_cfg, right_cfg, sensor_name)
    progress = (swing_z / target).clamp(0.0, 1.0)
    return progress * supported_lift.float() * flamingo_mdp._smoothstep(alpha, lo, hi)


def swing_height_overshoot_cost(env, command_name, left_cfg, right_cfg, sensor_name,
                                upper_height_m, scale_m, lo, hi):
    """Discourage both swing feet from rising beyond the approved height band."""
    supported_lift, swing_z, alpha = _swing_clearance(env, command_name, left_cfg, right_cfg, sensor_name)
    overshoot = ((swing_z - upper_height_m) / scale_m).clamp(0.0, 1.0)
    return overshoot.square() * supported_lift.float() * flamingo_mdp._smoothstep(alpha, lo, hi)


def single_support_side_tilt_penalty(env, command_name, sensor_name, threshold):
    """Limit outward lean while the requested foot alone supports the robot."""
    flag, side, _ = flamingo_mdp._fl_ctx(env, command_name)
    stance_contact, swing_contact = flamingo_mdp._fl_feet_found(env, sensor_name, side)
    single_support = (flag > 0.5) & (stance_contact > 0.5) & (swing_contact < 0.5)
    tilt_penalty = flamingo_mdp.fl_stance_side_tilt(env, command_name, threshold=threshold)
    return tilt_penalty.masked_fill(~single_support, 0.0)


def commanded_posture_stillness(env, command_name, left_cfg, right_cfg, sensor_name, std):
    """Award quiet joints after attaining the posture requested by the command."""
    flag, side, _ = flamingo_mdp._fl_ctx(env, command_name)
    stance, swing_contact = flamingo_mdp._fl_feet_found(env, sensor_name, side)
    supported_lift, swing_z, _ = _swing_clearance(env, command_name, left_cfg, right_cfg, sensor_name)
    two_feet = (stance > 0.5) & (swing_contact > 0.5)
    single_support = supported_lift & (swing_z >= MIN_SUPPORT_CLEARANCE_M)
    attained = torch.where(flag > 0.5, single_support, two_feet)
    return flamingo_mdp.fl_stillness(env, command_name, sensor_name, std) * attained.float()


def _settled_double_support(env, command_name, sensor_name):
    flag, side, alpha = flamingo_mdp._fl_ctx(env, command_name)
    stance, swing_contact = flamingo_mdp._fl_feet_found(env, sensor_name, side)
    return (flag < 0.5) & (alpha <= 0.02) & (stance > 0.5) & (swing_contact > 0.5)


def standing_joints_home_reward(env, command_name, sensor_name, asset_cfg, std):
    """Track the selected joints' HOME angles after returning to double support."""
    standing = _settled_double_support(env, command_name, sensor_name)
    robot = env.scene[asset_cfg.name]
    joint_error = robot.data.joint_pos[:, asset_cfg.joint_ids] - robot.data.default_joint_pos[:, asset_cfg.joint_ids]
    match = torch.exp(-(joint_error / std).square().mean(dim=-1))
    return match * standing.float()


def standing_head_home_reward(env, command_name, sensor_name, asset_cfg, std):
    return standing_joints_home_reward(env, command_name, sensor_name, asset_cfg, std)


def standing_head_overreach_cost(env, command_name, sensor_name, asset_cfg,
                                  neck_tolerance_rad, yaw_tolerance_rad, scale_rad):
    """Penalize backward neck extension and excessive head yaw during HOME holds."""
    standing = _settled_double_support(env, command_name, sensor_name)
    robot = env.scene[asset_cfg.name]
    joint_error = robot.data.joint_pos[:, asset_cfg.joint_ids] - robot.data.default_joint_pos[:, asset_cfg.joint_ids]
    # XgoDuck's head pivot moves rearward as neck_pitch increases.
    neck_excess = (joint_error[:, 0] - neck_tolerance_rad).clamp_min(0.0)
    yaw_excess = (joint_error[:, 1].abs() - yaw_tolerance_rad).clamp_min(0.0)
    cost = ((neck_excess.square() + yaw_excess.square()) / scale_rad**2).clamp_max(1.0)
    return cost.masked_fill(~standing, 0.0)


def left_support_head_yaw_overreach_cost(
    env, command_name, asset_cfg, target_yaw_rad, tolerance_rad, scale_rad,
):
    """Limit excess head yaw as the left-support command approaches its hold."""
    flag, side, alpha = flamingo_mdp._fl_ctx(env, command_name)
    robot = env.scene[asset_cfg.name]
    yaw = robot.data.joint_pos[:, asset_cfg.joint_ids[0]]
    home_yaw = robot.data.default_joint_pos[:, asset_cfg.joint_ids[0]]
    allowed_excursion = alpha * (target_yaw_rad - home_yaw).abs() + tolerance_rad
    excess = ((yaw - home_yaw).abs() - allowed_excursion).clamp_min(0.0)
    cost = (excess / scale_rad).clamp_max(1.0).square()
    # Keep the cost active if balance is lost while the lift is still commanded.
    left_lift = (flag > 0.5) & (side < 0)
    return (cost * flamingo_mdp._smoothstep(alpha, 0.6, 1.0)).masked_fill(~left_lift, 0.0)


def settled_sagittal_posture_reward(
    env, command_name, left_cfg, right_cfg, sensor_name, knee_cfg, head_pitch_cfg,
    stand_height_m, lift_height_m, lift_pitch_rad, lift_knee_targets, lift_head_pitch,
    height_std_m, pitch_std_rad, knee_std_rad, head_pitch_std_rad,
):
    """Keep the settled side profile close to HOME or the approved lift pose."""
    flag, side, alpha = flamingo_mdp._fl_ctx(env, command_name)
    stance, swing_contact = flamingo_mdp._fl_feet_found(env, sensor_name, side)
    supported_lift, swing_z, _ = _swing_clearance(env, command_name, left_cfg, right_cfg, sensor_name)
    lifting = flag > 0.5
    achieved = torch.where(
        lifting,
        supported_lift & (swing_z >= MIN_SUPPORT_CLEARANCE_M),
        (stance > 0.5) & (swing_contact > 0.5),
    )
    settled = (flag - alpha).abs() < 0.02

    robot = env.scene[knee_cfg.name]
    height = robot.data.root_link_pos_w[:, 2] - env.scene.terrain.env_origins[:, 2]
    target_height = torch.where(lifting, lift_height_m, stand_height_m)
    height_cost = ((height - target_height) / height_std_m).square()

    gravity = robot.data.projected_gravity_b
    pitch = torch.atan2(gravity[:, 0], gravity[:, 1:].norm(dim=-1))
    target_pitch = torch.where(lifting, lift_pitch_rad, 0.0)
    pitch_cost = ((pitch - target_pitch) / pitch_std_rad).square()

    knees = robot.data.joint_pos[:, knee_cfg.joint_ids]
    home_knees = robot.data.default_joint_pos[:, knee_cfg.joint_ids]
    home_knee_cost = ((knees - home_knees) / knee_std_rad).square().mean(dim=-1)
    support_knee = torch.where(side > 0, knees[:, 1], knees[:, 0])
    support_knee_target = torch.where(side > 0, lift_knee_targets[1], lift_knee_targets[0])
    lift_knee_cost = ((support_knee - support_knee_target) / knee_std_rad).square()
    knee_cost = torch.where(lifting, lift_knee_cost, home_knee_cost)

    head_pitch = robot.data.joint_pos[:, head_pitch_cfg.joint_ids]
    head_target = head_pitch.new_tensor(lift_head_pitch)
    lift_head_cost = ((head_pitch - head_target) / head_pitch_std_rad).square().mean(dim=-1)
    head_cost = torch.where(lifting, lift_head_cost, 0.0)

    match = torch.exp(-(height_cost + pitch_cost + knee_cost + head_cost))
    return match.masked_fill(~(settled & achieved), 0.0)


def make_xgoduck_flamingo_cycle_env_cfg(play: bool = False) -> ManagerBasedRlEnvCfg:
    """Train stand, lift, hold and lower on the XgoDuck model."""
    cfg = make_xgoduck_flamingo_hold_env_cfg(play=play)
    # Enable all named physical geoms against the floor and each other.
    # Keep MuJoCo's parent filtering for interlocking joint parts.
    collision = cfg.scene.entities["robot"].collisions[0]
    collision.contype = 3
    collision.conaffinity = 2
    cfg.episode_length_s = EPISODE_LENGTH_S
    cfg.metrics.pop('right_support_clear_fraction')
    cfg.events['push_robot'].interval_range_s = (3.0, 6.0)

    feet_sensor = "feet_ground_contact"
    left_site = SceneEntityCfg("robot", site_names=["left_foot"])
    right_site = SceneEntityCfg("robot", site_names=["right_foot"])

    # ── Rewards: drop the stage-1 (right-only, ungated) task terms ───────────
    for name in (
        "com_over_stance_foot", "stance_foot_grounded", "swing_foot_clear",
        "swing_foot_touch", "pose_flamingo", "gravity_flamingo", "stillness",
        "stance_side_tilt",
    ):
        cfg.rewards.pop(name, None)

    cfg.rewards["com_target"] = RewardTermCfg(
        func=flamingo_mdp.fl_com_target, weight=3.0,
        params={"command_name": "twist", "left_cfg": left_site, "right_cfg": right_site, "std": 0.03},
    )
    cfg.rewards["stance_foot_grounded"] = RewardTermCfg(
        func=flamingo_mdp.fl_stance_foot_grounded, weight=1.0,
        params={"command_name": "twist", "sensor_name": feet_sensor},
    )
    # +1 in stand, −1 on one foot (mixed sign by design; see mdp docstring).
    cfg.rewards["swing_foot_contact"] = RewardTermCfg(
        func=flamingo_mdp.fl_swing_foot_contact, weight=0.5,
        params={"command_name": "twist", "sensor_name": feet_sensor, "lo": 0.4, "hi": 0.9},
    )
    cfg.rewards["swing_foot_clear"] = RewardTermCfg(
        func=low_lift_clearance_reward, weight=1.5,
        params={"command_name": "twist", "left_cfg": left_site, "right_cfg": right_site,
                "sensor_name": feet_sensor, "target": SWING_CLEAR_TARGET_Z,
                "lo": 0.6, "hi": 1.0},
    )
    cfg.rewards["swing_height_overshoot"] = RewardTermCfg(
        func=swing_height_overshoot_cost, weight=-2.0,
        params={"command_name": "twist", "left_cfg": deepcopy(left_site), "right_cfg": deepcopy(right_site),
                "sensor_name": feet_sensor, "upper_height_m": SWING_CLEAR_TARGET_Z + SWING_OVERSHOOT_TOLERANCE_M,
                "scale_m": 0.04, "lo": 0.6, "hi": 1.0},
    )
    cfg.rewards["pose_track"] = RewardTermCfg(
        func=flamingo_mdp.fl_pose_track, weight=1.5,
        params={"command_name": "twist", "pose_right": FLAMINGO_POSE_RIGHT,
                "pose_left": FLAMINGO_POSE_LEFT, "std": 0.5, "mid_attenuation": 0.75},
    )
    cfg.rewards["gravity_track"] = RewardTermCfg(
        func=flamingo_mdp.fl_gravity_track, weight=2.0,
        params={"command_name": "twist", "gravity_right": FLAMINGO_GRAVITY_RIGHT,
                "gravity_left": FLAMINGO_GRAVITY_LEFT, "std": 0.15},
    )
    cfg.rewards["stillness"] = RewardTermCfg(
        func=commanded_posture_stillness, weight=1.0,
        params={"command_name": "twist", "sensor_name": feet_sensor, "std": 2.0,
                "left_cfg": deepcopy(left_site), "right_cfg": deepcopy(right_site)},
    )
    cfg.rewards["standing_leg_home"] = RewardTermCfg(
        func=standing_joints_home_reward, weight=3.0,
        params={"command_name": "twist", "sensor_name": feet_sensor, "std": 0.20,
                "asset_cfg": SceneEntityCfg("robot", joint_names=(r"(left|right)_(hip_yaw|hip_roll|hip_pitch|knee|ankle)",))},
    )
    cfg.rewards["standing_head_home"] = RewardTermCfg(
        func=standing_head_home_reward, weight=2.0,
        params={"command_name": "twist", "sensor_name": feet_sensor, "std": 0.25,
                "asset_cfg": SceneEntityCfg("robot", joint_names=("neck_pitch", "head_pitch", "head_yaw", "head_roll"))},
    )
    cfg.rewards["standing_head_overreach"] = RewardTermCfg(
        func=standing_head_overreach_cost, weight=-2.0,
        params={"command_name": "twist", "sensor_name": feet_sensor,
                "asset_cfg": SceneEntityCfg("robot", joint_names=("neck_pitch", "head_yaw"), preserve_order=True),
                "neck_tolerance_rad": math.radians(8.0), "yaw_tolerance_rad": math.radians(12.0),
                "scale_rad": math.radians(20.0)},
    )
    cfg.rewards["left_support_head_yaw_overreach"] = RewardTermCfg(
        func=left_support_head_yaw_overreach_cost, weight=-1.0,
        params={
            "command_name": "twist",
            "asset_cfg": SceneEntityCfg("robot", joint_names=("head_yaw",)),
            "target_yaw_rad": FLAMINGO_POSE_LEFT[7],
            "tolerance_rad": math.radians(5.0),
            "scale_rad": math.radians(20.0),
        },
    )
    cfg.rewards["sagittal_posture"] = RewardTermCfg(
        func=settled_sagittal_posture_reward, weight=2.0,
        params={
            "command_name": "twist", "sensor_name": feet_sensor,
            "left_cfg": deepcopy(left_site), "right_cfg": deepcopy(right_site),
            "knee_cfg": SceneEntityCfg("robot", joint_names=("left_knee", "right_knee"), preserve_order=True),
            "head_pitch_cfg": SceneEntityCfg("robot", joint_names=("neck_pitch", "head_pitch"), preserve_order=True),
            "stand_height_m": XGODUCK_STAND_Z, "lift_height_m": FLAMINGO_Z,
            "lift_pitch_rad": FLAMINGO_BASE_PITCH,
            "lift_knee_targets": (FLAMINGO_POSE_LEFT[3], FLAMINGO_POSE_RIGHT[12]),
            "lift_head_pitch": tuple(FLAMINGO_POSE_RIGHT[5:7]),
            "height_std_m": 0.015, "pitch_std_rad": math.radians(8.0),
            "knee_std_rad": 0.20, "head_pitch_std_rad": 0.25,
        },
    )
    # ≤ 0 → POSITIVE weight.
    cfg.rewards["stance_side_tilt"] = RewardTermCfg(
        func=single_support_side_tilt_penalty, weight=4.0,
        params={"command_name": "twist", "sensor_name": feet_sensor,
                "threshold": STANCE_SIDE_TILT_THRESHOLD},
    )
    # Success indicator. mjlab skips weight-0 terms entirely (nothing logged),
    # so it carries a token weight: ≤ 0.3 per episode, readable in wandb.
    cfg.rewards["commanded_support"] = RewardTermCfg(
        func=flamingo_mdp.fl_single_support_success, weight=1e-3,
        params={"command_name": "twist", "sensor_name": feet_sensor},
    )

    # ── Command: posture flag + side in the twist slots ───────────────────────
    command = cfg.commands["twist"]
    command.resampling_time_range = POSTURE_DWELL_S
    base_kwargs = {k: v for k, v in vars(command).items() if k != "rel_turn_in_place_envs"}
    cfg.commands["twist"] = flamingo_mdp.FlamingoCommandCfg(
        **{**base_kwargs, "flamingo_prob": FLAMINGO_PROB, "ramp_s": RAMP_S,
           "zero_side_prob": ZERO_SIDE_PROB}
    )

    # ── Spawn: in-pose (either side) or standing; flag drawn by the command ───
    cfg.events.pop("set_flamingo_state", None)
    cfg.events["set_flamingo_cycle_state"] = EventTermCfg(
        func=flamingo_mdp.set_flamingo_cycle_state,
        mode="reset",
        params={
            "pose_right": FLAMINGO_POSE_RIGHT,
            "pose_left": FLAMINGO_POSE_LEFT,
            "base_roll": FLAMINGO_BASE_ROLL,
            "base_pitch": FLAMINGO_BASE_PITCH,
            "z_min": FLAMINGO_Z,
            "z_max": (RIGHT["z_max"] + LEFT["z_max"]) / 2,
            "command_name": "twist",
            "tilt_noise": math.radians(3.0),
            "joint_noise_std": 0.05,
            "in_pose_prob": IN_POSE_PROB,
            "standing_z_min": XGODUCK_STAND_Z - 0.005,
            "standing_z_max": XGODUCK_STAND_Z + 0.005,
        },
    )

    # ── Curricula: transitions are harder than the hold → later ramps ─────────
    # Lesson from stage-1 run flamingo-s1-long (2026-08-29): the 0.25 m/s push
    # stage (it 1000) on top of the −1.0 action-rate tax halved the reward and
    # the policy never recovered (jittery, saturated actions). Pushes stop at
    # MAX_PUSH and the smoothness tax at MAX_ACTION_RATE_W here.
    cfg.curriculum["push_magnitude"].params["push_stages"] = [
        {"step": 0,                         "velocity_range": {"x": (0.0, 0.0),    "y": (0.0, 0.0)}},
        {"step": 500 * NUM_STEPS_PER_ENV,   "velocity_range": {"x": (-0.08, 0.08), "y": (-0.08, 0.08)}},
        {"step": 1000 * NUM_STEPS_PER_ENV,  "velocity_range": {"x": (-MAX_PUSH, MAX_PUSH), "y": (-MAX_PUSH, MAX_PUSH)}},
    ]
    cfg.curriculum["action_rate_weight"].params["weight_stages"] = [
        {"step": 0,                         "weight": -0.1},
        {"step": 600 * NUM_STEPS_PER_ENV,   "weight": MAX_ACTION_RATE_W},
    ]
    cfg.curriculum["torque_rate_weight"].params["weight_stages"] = [
        {"step": 0,                         "weight": 0.0},
        {"step": 800 * NUM_STEPS_PER_ENV,   "weight": -1e-3},
    ]
    cfg.curriculum["com_std"].params["reward_name"] = "com_target"
    cfg.curriculum["com_std"].params["param_stages"] = [
        {"step": 0,                         "params": {"std": 0.03}},
        {"step": 700 * NUM_STEPS_PER_ENV,   "params": {"std": 0.02}},
    ]
    cfg.curriculum["in_pose_prob"] = CurriculumTermCfg(
        func=microduck_mdp.event_param_curriculum,
        params={
            "event_name": "set_flamingo_cycle_state",
            "param_stages": [
                {"step": 0,                        "params": {"in_pose_prob": 0.6}},
                {"step": 600 * NUM_STEPS_PER_ENV,  "params": {"in_pose_prob": 0.4}},
                {"step": 1200 * NUM_STEPS_PER_ENV, "params": {"in_pose_prob": 0.3}},
            ],
        },
    )
    # Compare these two passive episode means to distinguish command exposure
    # from correct support, without counting double-foot standing as a success.
    cfg.metrics["cycle_lift_command_fraction"] = MetricsTermCfg(func=_lift_command_active)
    cfg.metrics["cycle_lift_clear_fraction"] = MetricsTermCfg(
        func=_lift_clear_active,
        params={"left_cfg": deepcopy(left_site), "right_cfg": deepcopy(right_site),
                "sensor_name": feet_sensor},
    )
    for label, side in (("left_support", -1), ("right_support", 1)):
        cfg.metrics[f"cycle_{label}_command_fraction"] = MetricsTermCfg(
            func=_lift_command_active, params={"support_side": side},
        )
        cfg.metrics[f"cycle_{label}_clear_fraction"] = MetricsTermCfg(
            func=_lift_clear_active,
            params={"left_cfg": deepcopy(left_site), "right_cfg": deepcopy(right_site),
                    "sensor_name": feet_sensor, "support_side": side},
        )
    return cfg


XgoduckFlamingoCycleRlCfg = deepcopy(XgoduckFlamingoHoldRlCfg)
XgoduckFlamingoCycleRlCfg.experiment_name = "xgoduck_flamingo_cycle"
XgoduckFlamingoCycleRlCfg.run_name = "xgoduck_flamingo_cycle"
XgoduckFlamingoCycleRlCfg.max_iterations = 10_000
