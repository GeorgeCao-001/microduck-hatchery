"""Local reconstruction of unavailable home-shape rewards, not upstream source.

Only Flamingo uses this module. Existing parameter names/scales are retained.
Footprint means left-minus-right foot sites in the root yaw frame; height is
root-link z above the mean foot-site z. These definitions are recorded explicitly
because the source snapshot does not contain the original implementation.
"""
import torch

from mjlab.managers.scene_entity_config import SceneEntityCfg
from .mdp import _servo_joint_pos, _servo_default_joint_pos
from .flamingo_mdp import _fl_ctx, _fl_feet_found, _fl_site_xyz


def reset_stand_shape_clock(env, env_ids):
    if not hasattr(env, '_flamingo_stand_elapsed'):
        env._flamingo_stand_elapsed = torch.zeros(env.num_envs, device=env.device)
        env._flamingo_stand_clock_step = -1
    env._flamingo_stand_elapsed[env_ids] = 0.


def _stand_gate(env, command_name, gate_alpha_max, settle_delay_s, settle_ramp_s):
    if not hasattr(env, '_flamingo_stand_elapsed'):
        reset_stand_shape_clock(env, slice(None))
    flag, _, alpha = _fl_ctx(env, command_name)
    eligible = (flag < .5) & (alpha <= gate_alpha_max)
    if env._flamingo_stand_clock_step != env.common_step_counter:
        env._flamingo_stand_elapsed.copy_(torch.where(
            eligible, env._flamingo_stand_elapsed + env.step_dt, 0.))
        env._flamingo_stand_clock_step = env.common_step_counter
    return eligible.float() * ((env._flamingo_stand_elapsed - settle_delay_s)
                               / max(settle_ramp_s, 1.e-6)).clamp(0., 1.)


def _shape(env, asset_cfg, left_cfg, right_cfg, reference_xy, reference_height):
    asset, left, right = _fl_site_xyz(env, left_cfg, right_cfg)
    root = env.scene[asset_cfg.name].data
    q = root.root_link_quat_w
    w, x, y, z = q.unbind(-1)
    yaw = torch.atan2(2. * (w*z + x*y), 1. - 2. * (y*y + z*z))
    c, s = yaw.cos(), yaw.sin()
    delta = left[:, :2] - right[:, :2]
    local_xy = torch.stack((c*delta[:, 0] + s*delta[:, 1],
                            -s*delta[:, 0] + c*delta[:, 1]), dim=-1)
    ref = local_xy.new_tensor(reference_xy)
    footprint_error = (local_xy - ref).norm(dim=-1)
    height = root.root_link_pos_w[:, 2] - .5*(left[:, 2] + right[:, 2])
    return asset, footprint_error, (height - reference_height).abs()


def stand_home_shape(env, command_name, asset_cfg, gate_alpha_max=.02,
                     settle_delay_s=.1, settle_ramp_s=.5, leg_deadband_rad=.07,
                     head_deadband_rad=.12, leg_error_scale_rad=.2,
                     head_error_scale_rad=.35, head_cost_ratio=.25):
    gate = _stand_gate(env, command_name, gate_alpha_max, settle_delay_s, settle_ramp_s)
    asset = env.scene[asset_cfg.name]
    error = (_servo_joint_pos(env, asset) - _servo_default_joint_pos(env, asset)).abs()
    leg = error[:, [0, 1, 2, 3, 4, 9, 10, 11, 12, 13]]
    head = error[:, 5:9]
    cost = ((leg - leg_deadband_rad).clamp_min(0.) / leg_error_scale_rad).square().mean(-1)
    cost += head_cost_ratio * ((head - head_deadband_rad).clamp_min(0.)
                               / head_error_scale_rad).square().mean(-1)
    return gate * torch.exp(-cost)


def stand_height(env, command_name, asset_cfg, left_cfg, right_cfg, reference_xy,
                 reference_height, gate_alpha_max=.02, settle_delay_s=.1,
                 settle_ramp_s=.5, height_deadband_m=.005, height_error_scale_m=.02):
    gate = _stand_gate(env, command_name, gate_alpha_max, settle_delay_s, settle_ramp_s)
    _, _, error = _shape(env, asset_cfg, left_cfg, right_cfg, reference_xy, reference_height)
    return gate * torch.exp(-((error - height_deadband_m).clamp_min(0.)
                              / height_error_scale_m).square())


def stand_footprint(env, command_name, asset_cfg, left_cfg, right_cfg, reference_xy,
                    reference_height, gate_alpha_max=.02, settle_delay_s=.1,
                    settle_ramp_s=.5, footprint_deadband_m=.005,
                    footprint_error_scale_m=.025):
    gate = _stand_gate(env, command_name, gate_alpha_max, settle_delay_s, settle_ramp_s)
    _, error, _ = _shape(env, asset_cfg, left_cfg, right_cfg, reference_xy, reference_height)
    return gate * torch.exp(-((error - footprint_deadband_m).clamp_min(0.)
                              / footprint_error_scale_m).square())


def support_shape_success(env, command_name, asset_cfg, left_cfg, right_cfg,
                          reference_xy, reference_height, sensor_name,
                          max_leg_error_rad=.21, max_height_error_m=.015,
                          max_footprint_error_m=.015):
    """Per-control-step attainment diagnostic, not an episode success rate/gate."""
    flag, side, alpha = _fl_ctx(env, command_name)
    stance, swing = _fl_feet_found(env, sensor_name, side)
    asset, footprint_error, height_error = _shape(
        env, asset_cfg, left_cfg, right_cfg, reference_xy, reference_height)
    error = (_servo_joint_pos(env, asset) - _servo_default_joint_pos(env, asset)).abs()
    leg_error = error[:, [0, 1, 2, 3, 4, 9, 10, 11, 12, 13]].amax(-1)
    home_shape = ((leg_error <= max_leg_error_rad) &
                  (height_error <= max_height_error_m) &
                  (footprint_error <= max_footprint_error_m)).float()
    supported = torch.where(flag > .5, stance*(1.-swing), stance*swing*home_shape)
    return supported * ((flag-alpha).abs() <= .02).float()
