"""Independent, deterministic policy assessment; never changes the training env.

Creating an assessment environment requires explicit GPU/simulation authorization.
Standalone reports go to /tmp; training assessments use the run's normal logs.
"""

import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import random
import time

import numpy as np
import torch
from rsl_rl.models import MLPModel

EVALUATION_CONFIG = {"interval": 500, "num_envs": 64, "seeds": [1042, 1043, 1044, 1045],
                     "timeout_s": 8., "follow_s": 2.}


def wilson(successes, attempts):
    if attempts == 0:
        return None, None
    z, p = 1.959963984540054, successes / attempts
    denominator = 1. + z*z/attempts
    center = (p + z*z/(2*attempts)) / denominator
    radius = z * math.sqrt(p*(1-p)/attempts + z*z/(4*attempts*attempts)) / denominator
    return max(0., center-radius), min(1., center+radius)


@contextmanager
def preserve_rng(device):
    python_state, numpy_state = random.getstate(), np.random.get_state()
    device = torch.device(device)
    devices = [device.index or 0] if device.type == "cuda" else []
    try:
        with torch.random.fork_rng(devices=devices):
            yield
    finally:
        random.setstate(python_state)
        np.random.set_state(numpy_state)


def policy_from_state(obs, model_cfg, state_dict, device):
    # Only pass official MLPModel parameters; do not copy its live Normal cache.
    kwargs = {name: deepcopy(model_cfg[name]) for name in
              ("hidden_dims", "activation", "obs_normalization", "distribution_cfg")}
    policy = MLPModel(obs, {"actor": ["actor"]}, "actor", 14, **kwargs).to(device)
    policy.load_state_dict(state_dict, strict=True)
    policy.eval()
    policy.requires_grad_(False)
    return policy


def report_for_records(records):
    recoveries = [record for record in records if record["class"] != "standing"]
    result = {}
    for name in dict.fromkeys(record["class"] for record in records):
        chosen = [record for record in records if record["class"] == name]
        tracking = {}
        for key in ("mean_velocity_error_m_s", "mean_relative_velocity_error",
                    "mean_yaw_error_rad_s", "mean_relative_yaw_error"):
            values = [row[key] for row in chosen if row.get(key) is not None]
            if values:
                tracking[key] = sum(values)/len(values)
        if name == "standing":
            result[name] = {"episodes": len(chosen), "no_fall_rate":
                            sum(not row["refell"] and not row["failed"] for row in chosen)/len(chosen),
                            **tracking}
            continue
        successes = sum(row["success"] for row in chosen)
        low, high = wilson(successes, len(chosen))
        recovered = [row for row in chosen if row["success"]]
        result[name] = {"successes": successes, "attempts": len(chosen),
                        "success_rate": successes/len(chosen), "ci95_low": low, "ci95_high": high,
                        "mean_recovery_s": sum(row["recovery_s"] for row in recovered)/len(recovered) if recovered else None,
                        "follow_no_refall_rate": sum(not row["refell"] and not row["failed"] for row in recovered)/len(recovered) if recovered else None,
                        "follow_refall_rate": sum(row["refell"] or row["failed"] for row in recovered)/len(recovered) if recovered else None,
                        **tracking}
    count = len(recoveries)
    successes = sum(row["success"] for row in recoveries)
    low, high = wilson(successes, count)
    return {"classes": result, "overall": {"successes": successes, "attempts": count,
        "success_rate": successes/count if count else None, "ci95_low": low, "ci95_high": high},
        "records": records}


def evaluate_actor(env_cfg, actor_cfg, actor_state, device, settings=None, labels=range(6), clip_actions=None):
    """Four independently seeded worlds; normal DR/noise, no extra push events."""
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.managers import MetricsTermCfg
    from mjlab.rl import RslRlVecEnvWrapper
    from mjlab_microduck.tasks import mdp
    from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import RECOVERY_CRITERIA
    from mjlab_microduck.tasks.xgoduck_velocity_env_cfg import make_xgoduck_velocity_env_cfg
    settings = dict(EVALUATION_CONFIG if settings is None else settings)
    if not 1 <= settings["num_envs"] <= 64:
        raise ValueError("Independent evaluation is bounded to 64 parallel environments")
    records, start = [], time.monotonic()
    # Reset, stepping, and destruction share the same scope: delay buffers can
    # be created during a step and must not be reset outside InferenceMode.
    with preserve_rng(device), torch.inference_mode():
        for seed in settings["seeds"]:
            cfg = deepcopy(env_cfg)
            cfg.seed = seed
            cfg.scene.num_envs = settings["num_envs"]
            # The walking recipe pins its curricula at their final stage. Keep
            # them: clearing all curricula would silently lose runtime DR ranges.
            walk_keys = set(make_xgoduck_velocity_env_cfg().curriculum)
            cfg.curriculum = {name: term for name, term in cfg.curriculum.items() if name in walk_keys}
            cfg.events.pop("topple_push", None)
            cfg.events.pop("push_robot", None)
            cfg.terminations.pop("fell_over", None)
            cfg.terminations.pop("fallen_too_long", None)
            reset = cfg.events["random_prone_init"]
            reset.params["stage_index"] = 4
            reset.params["evaluation_class"] = 0
            # Capture before automatic resets. Functions keep closure identity
            # when the framework deep-copies cfg; callable instances do not.
            capture = {}
            def observe(env, **criteria):
                state = mdp.joint_recovery_update(env, **criteria)
                data = env.scene["robot"].data
                command = env.command_manager.get_command("twist")
                capture["frame"] = {
                    **{key: state[key].clone() for key in ("completed", "failed", "elapsed", "fallen_s")},
                    "z": (data.root_link_pos_w[:, 2]-env.scene.terrain.env_origins[:, 2]).clone(),
                    "velocity_error": (data.root_link_lin_vel_b[:, :2]-command[:, :2]).norm(dim=1),
                    "command_speed": command[:, :2].norm(dim=1),
                    "yaw_error": (data.root_link_ang_vel_b[:, 2]-command[:, 2]).abs(),
                    "yaw_command": command[:, 2].abs(),
                }
                return state["completions"]
            cfg.metrics["assessment_capture"] = MetricsTermCfg(func=observe,
                params=deepcopy(RECOVERY_CRITERIA), reduce="last")
            raw = ManagerBasedRlEnv(cfg=cfg, device=device, render_mode=None)
            env = RslRlVecEnvWrapper(raw, clip_actions=clip_actions)
            try:
                policy = policy_from_state(env.get_observations(), actor_cfg, actor_state, device)
                for label in labels:
                    raw.event_manager.get_term_cfg("random_prone_init").params["evaluation_class"] = label
                    raw.reset(seed=seed)
                    obs = env.get_observations()
                    n = raw.num_envs
                    complete = torch.zeros(n, dtype=torch.bool, device=device)
                    failed = torch.zeros_like(complete)
                    refell = torch.zeros_like(complete)
                    first = torch.full((n,), float("inf"), device=device)
                    error_sum = torch.zeros(n, device=device)
                    relative_sum = torch.zeros_like(error_sum)
                    frames = torch.zeros_like(error_sum)
                    relative_frames = torch.zeros_like(error_sum)
                    yaw_sum = torch.zeros_like(error_sum)
                    yaw_relative_sum = torch.zeros_like(error_sum)
                    yaw_relative_frames = torch.zeros_like(error_sum)
                    heights = []
                    with torch.inference_mode():
                        steps = math.ceil((settings["timeout_s"]+settings["follow_s"])/raw.step_dt)
                        for step in range(1, steps+1):
                            action = policy(obs, stochastic_output=False)
                            bad_action = ~torch.isfinite(action).all(dim=1)
                            obs, _, done, _ = env.step(torch.nan_to_num(action))
                            sample = capture["frame"]
                            elapsed = step*raw.step_dt
                            failed |= bad_action
                            if label:
                                fresh = sample["completed"] & ~complete & ~failed
                                first[fresh] = elapsed
                                complete |= fresh
                                pending = ~complete & ~failed
                                failed |= pending & (sample["failed"] | done.bool() |
                                                      (elapsed >= settings["timeout_s"]-1e-6))
                            else:
                                failed |= done.bool()
                            follow = complete & (elapsed <= first+settings["follow_s"]+1e-6)
                            refell |= follow & (sample["fallen_s"] >= RECOVERY_CRITERIA["min_fallen_s"]-1e-6)
                            failed |= follow & done.bool()
                            track = (follow & ~failed) if label else ~failed
                            track &= torch.isfinite(sample["velocity_error"])
                            error_sum += torch.where(track, sample["velocity_error"], 0.)
                            frames += track.float()
                            moving = track & (sample["command_speed"] > .05)
                            relative_sum += torch.where(moving, sample["velocity_error"]/sample["command_speed"].clamp_min(.05), 0.)
                            relative_frames += moving.float()
                            yaw_sum += torch.where(track, sample["yaw_error"], 0.)
                            turning = track & (sample["yaw_command"] > .05)
                            yaw_relative_sum += torch.where(turning, sample["yaw_error"]/sample["yaw_command"].clamp_min(.05), 0.)
                            yaw_relative_frames += turning.float()
                            if label == 0:
                                refell |= sample["fallen_s"] >= RECOVERY_CRITERIA["min_fallen_s"]-1e-6
                                heights.append(sample["z"].detach().cpu())
                            if label and bool(((failed & ~complete) | (complete & (elapsed >= first+settings["follow_s"]-1e-6))).all()):
                                break
                    for index in range(n):
                        height_values = torch.stack(heights)[:, index] if heights else torch.empty(0)
                        height_values = height_values[torch.isfinite(height_values)]
                        records.append({"class": mdp._RECOVERY_TEACHER_CLASSES[label], "seed": seed,
                            "success": bool(complete[index]) if label else False,
                            "failed": bool(failed[index]), "refell": bool(refell[index]),
                            "recovery_s": float(first[index]) if complete[index] else None,
                            "mean_velocity_error_m_s": float(error_sum[index]/frames[index]) if frames[index] else None,
                            "mean_relative_velocity_error": float(relative_sum[index]/relative_frames[index]) if relative_frames[index] else None,
                            "mean_yaw_error_rad_s": float(yaw_sum[index]/frames[index]) if frames[index] else None,
                            "mean_relative_yaw_error": float(yaw_relative_sum[index]/yaw_relative_frames[index]) if yaw_relative_frames[index] else None,
                            "tracking_frames": int(frames[index]), "relative_tracking_frames": int(relative_frames[index]),
                            "height_p05_m": float(torch.quantile(height_values, .05)) if height_values.numel() else None})
            finally:
                env.close()
    report = report_for_records(records)
    report.update(duration_s=time.monotonic()-start, settings=settings,
                  criteria=dict(RECOVERY_CRITERIA), action_mode="deterministic",
                  extra_pushes=False, observation_noise=env_cfg.observations["actor"].enable_corruption,
                  standing_in_recovery_denominator=False)
    return report


def publish_report(report, writer, iteration):
    for name, values in {**report["classes"], "overall": report["overall"]}.items():
        for key, value in values.items():
            if isinstance(value, (int, float)):
                writer.add_scalar(f"Metrics/independent_recovery/{name}/{key}", value, iteration)
    writer.add_scalar("Perf/independent_evaluation_s", report["duration_s"], iteration)
    writer.add_scalar("Metrics/independent_recovery/evaluation_failed", 0, iteration)
    writer.flush()


def live_metrics(env):
    """Read actual current commands and state; never changes sampling or rewards."""
    command = env.command_manager.get_command("twist")
    x, y, yaw = command.unbind(dim=1)
    eps = 1e-4
    xzero, yzero, wzero = x.abs() <= eps, y.abs() <= eps, yaw.abs() <= eps
    masks = {"standing": xzero & yzero & wzero,
             "forward": (x > eps) & yzero & wzero,
             "backward": (x < -eps) & yzero & wzero,
             "lateral": xzero & ~yzero & wzero,
             "turn_in_place": xzero & yzero & ~wzero}
    masks["combined"] = ~torch.stack(list(masks.values())).any(dim=0)
    result = {f"Metrics/command_envs/{name}": int(mask.sum()) for name, mask in masks.items()}
    for name in ("head_pose", "body_pose"):
        active = env.command_manager.get_command(name).abs().amax(dim=1) > eps
        result[f"Metrics/posture_commands/{name}_active_envs"] = int(active.sum())
    data = env.scene["robot"].data
    error = (data.root_link_lin_vel_b[:, :2]-command[:, :2]).norm(dim=1)
    speed = command[:, :2].norm(dim=1)
    yaw_error = (data.root_link_ang_vel_b[:, 2]-yaw).abs()
    moving, turning = speed > .05, yaw.abs() > .05
    result.update({"Metrics/tracking_snapshot/error_vel_xy_m_s": float(error.mean()),
                   "Metrics/tracking_snapshot/error_yaw_rad_s": float(yaw_error.mean()),
                   "Metrics/tracking_snapshot/relative_xy_valid_envs": int(moving.sum()),
                   "Metrics/tracking_snapshot/relative_yaw_valid_envs": int(turning.sum()),
                   "Metrics/behavior/trunk_height_m": float((data.root_link_pos_w[:, 2]-env.scene.terrain.env_origins[:, 2]).mean())})
    if moving.any():
        result["Metrics/tracking_snapshot/relative_error_vel_xy"] = float((error[moving]/speed[moving]).mean())
    if turning.any():
        result["Metrics/tracking_snapshot/relative_error_yaw"] = float((yaw_error[turning]/yaw[turning].abs()).mean())
    q = data.root_link_quat_w
    result["Metrics/behavior/tilt_deg"] = float(torch.rad2deg(torch.acos((1.-2*(q[:,1].square()+q[:,2].square())).clamp(-1.,1.))).mean())
    state = getattr(env, "_joint_recovery", None)
    if state is not None:
        result["Metrics/behavior/recovering_envs"] = int(state["active"].sum())
    sampler = getattr(env, "_recovery_teacher_state", None)
    if sampler is not None:
        from mjlab_microduck.tasks.mdp import _RECOVERY_TEACHER_CLASSES
        for index, name in enumerate(_RECOVERY_TEACHER_CLASSES):
            result[f"Metrics/reset_envs/{name}"] = int((sampler["labels"] == index).sum())
    return result


def write_report(report, destination, writer=None, iteration=None):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary = destination.with_suffix(".json.pending")
    temporary.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)+"\n")
    temporary.replace(destination)
    if writer is not None:
        publish_report(report, writer, iteration)


def main():
    import mjlab.tasks
    from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import (
        make_xgoduck_velstand_env_cfg, XgoduckVelStandRlCfg, WALK_TEACHER, RECOVERY_TEACHER)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--run-directory", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    env_cfg = make_xgoduck_velstand_env_cfg()
    agent_cfg = XgoduckVelStandRlCfg
    run = None
    if args.run_directory:
        import dataclasses
        from mjlab_microduck.frozen_config import restore_frozen, _ordered, parent_mapping_orders
        run = args.run_directory.resolve(strict=True)
        workspace = Path(__file__).resolve().parents[2]
        if not run.is_relative_to(workspace/"logs/rsl_rl") or not args.checkpoint or args.checkpoint.resolve().parent != run:
            parser.error("Background assessment must belong to its checkpoint's workspace run")
        manifest = json.loads((run/"manifest.json").read_text())
        source = (run/manifest["config"]["effective_path"]).read_bytes()
        if hashlib.sha256(source).hexdigest() != manifest["config"]["effective_sha256"]:
            parser.error("Assessment frozen config hash mismatch")
        frozen = json.loads(source)
        orders = parent_mapping_orders(frozen,run)
        env_cfg = restore_frozen(env_cfg, _ordered(frozen["env"],orders,"/env"))
        agent_cfg = restore_frozen(agent_cfg, _ordered(frozen["agent"],orders,"/agent"))
        args.output_dir = run/"evaluations"
    elif args.output_dir is None or not args.output_dir.resolve().is_relative_to(Path("/tmp")):
        parser.error("Standalone assessment outputs must be under /tmp")
    if args.baseline:
        policies = [("walk_teacher", WALK_TEACHER, [0]),
                    ("recovery_teacher", RECOVERY_TEACHER, [1, 2, 3, 4, 5])]
    elif args.checkpoint:
        policies = [("student", args.checkpoint, range(6))]
    else:
        parser.error("Choose --baseline or --checkpoint")
    for role, checkpoint, labels in policies:
        state = torch.load(checkpoint, map_location="cpu", weights_only=False)
        destination = args.output_dir/(f"model_{state['iter']}.json" if run else role+".json")
        status = destination.with_suffix(".status.json")
        def mark(job_state, **extra):
            import os
            status.parent.mkdir(parents=True,exist_ok=True)
            temporary = status.with_suffix(".json.pending")
            temporary.write_text(json.dumps({"state":job_state,"pid":os.getpid(),"checkpoint":str(checkpoint),**extra})+"\n")
            temporary.replace(status)
        mark("running")
        try:
            report = evaluate_actor(env_cfg, asdict(agent_cfg.actor),
                                    state["actor_state_dict"], args.device, labels=labels,
                                    settings=agent_cfg.evaluation_cfg, clip_actions=agent_cfg.clip_actions)
            report.update(role=role, checkpoint=str(checkpoint), iteration=state["iter"],
                          checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest())
            write_report(report, destination)
            mark("completed", report=str(destination))
            print(role, json.dumps({"classes":report["classes"], "overall":report["overall"]}), flush=True)
            print("Report:", destination, flush=True)
        except BaseException as error:
            mark("failed",error=str(error))
            raise


if __name__ == "__main__":
    main()
