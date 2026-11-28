"""Train through mjlab with the Web v1 manifest and a frozen effective config.

Use the shared mjlab launcher. Training arguments and PPO behavior are handled
by mjlab; this entry point adds UTC run directories and lifecycle metadata.
"""

import argparse
import dataclasses
import hashlib
import json
import math
import os
import re
import runpy
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path

from mjlab_microduck.run_manifest import begin_run, mark_state
from mjlab_microduck.frozen_config import json_config, build_resume_config, config_differences, mapping_orders


def update_launch_metadata(run_dir, record, state):
    raw = os.environ.get("WEB_TRAIN_LAUNCH_METADATA")
    if not raw:
        return
    path = Path(raw).resolve()
    workspace = Path(__file__).resolve().parents[1]
    if path.parent != workspace / "run_logs":
        raise ValueError("Launch metadata must belong to this workspace")
    metadata = json.loads(path.read_text())
    metadata.update(run_directory=str(run_dir), run_id=record["run_id"], status=state)
    temporary = path.with_suffix(".json.pending")
    temporary.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n")
    os.replace(temporary, path)



def parse_initialization_options():
    """Remove local checkpoint options before mjlab parses its normal CLI."""
    parser = argparse.ArgumentParser(add_help=False)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--warmstart-checkpoint", type=Path)
    source.add_argument("--resume-checkpoint", type=Path)
    parser.add_argument("--resume-log", type=Path)
    parser.add_argument("--push-quiet-tail-s", type=float, choices=(0.,1.5,2.))
    parser.add_argument("--warmstart-action-std", type=float)
    parser.add_argument("--flat-tracking-refinement", action="store_true")
    options, forwarded = parser.parse_known_args()
    mixed = "Mjlab-VelStand-Flat-XgoDuck" in forwarded
    walking_teacher = "Mjlab-Velocity-Flat-XgoDuck-Teacher" in forwarded
    if options.flat_tracking_refinement and (not mixed or options.resume_checkpoint is None):
        parser.error("--flat-tracking-refinement requires a mixed-task --resume-checkpoint")
    native_resume = "--agent.resume" in forwarded or "--agent.resume=True" in forwarded
    if mixed and options.warmstart_checkpoint is None and options.resume_checkpoint is None and not native_resume:
        import mjlab.tasks
        from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import STUDENT_INITIAL
        options.warmstart_checkpoint = STUDENT_INITIAL
    if walking_teacher and options.warmstart_checkpoint is None and options.resume_checkpoint is None and not native_resume:
        import mjlab.tasks
        from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import SOURCE_CHECKPOINT
        options.resume_checkpoint = SOURCE_CHECKPOINT
    if options.resume_log is not None and options.resume_checkpoint is None:
        parser.error("--resume-log requires --resume-checkpoint")
    if options.warmstart_action_std is not None:
        if options.warmstart_checkpoint is None:
            parser.error("--warmstart-action-std requires --warmstart-checkpoint")
        if not math.isfinite(options.warmstart_action_std) or options.warmstart_action_std <= 0:
            parser.error("action std must be finite and positive")
    sys.argv = [sys.argv[0], *forwarded]
    if options.resume_checkpoint is not None:
        allowed = {"--agent.max-iterations","--agent.run-name","--agent.resume",
                   "--agent.seed","--agent.save-interval","--agent.logger",
                   "--env.scene.num-envs","--help"}
        explicit = {token.split("=",1)[0] for token in forwarded if token.startswith("--")}
        if explicit-allowed:
            parser.error(f"Stage resume accepts only declared run controls; unsupported: {sorted(explicit-allowed)}")
        if walking_teacher:
            from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import prepare_walking_resume
            loaded,initialization,parent = prepare_walking_resume(options.resume_checkpoint)
            return loaded,initialization,None,None,parent
        if mixed:
            from mjlab_microduck.recovery_resume import prepare_mixed_resume
            loaded, initialization, parent_effective = prepare_mixed_resume(options.resume_checkpoint)
            initialization["flat_tracking_refinement"] = options.flat_tracking_refinement
            return loaded, initialization, None, None, parent_effective
        from mjlab_microduck.recovery_resume import prepare_resume
        loaded, initialization, parent_effective = prepare_resume(
            options.resume_checkpoint, quiet_tail_s=options.push_quiet_tail_s,
            log_path=options.resume_log,
        )
        return loaded, initialization, None, initialization["push_quiet_tail_s"], parent_effective
    if options.warmstart_checkpoint is None:
        return None, None, None, options.push_quiet_tail_s, None
    import torch
    checkpoint = options.warmstart_checkpoint.expanduser().resolve()
    if not checkpoint.is_file():
        parser.error(f"checkpoint does not exist: {checkpoint}")
    checkpoint_bytes = checkpoint.read_bytes()
    loaded = torch.load(checkpoint, map_location="cpu", weights_only=False)
    if not isinstance(loaded.get("actor_state_dict"), dict):
        parser.error("warm start requires an actor_state_dict checkpoint")
    parent_path = checkpoint.parent / "manifest.json"
    parent = json.loads(parent_path.read_text()) if parent_path.is_file() else {}
    initialization = {
        "mode": "actor_only_warmstart",
        "parent_run_id": parent.get("run_id"),
        "parent_task_id": parent.get("task_id"),
        "checkpoint": str(checkpoint),
        "checkpoint_sha256": hashlib.sha256(checkpoint_bytes).hexdigest(),
        "checkpoint_iteration": loaded.get("iter"),
        "actor_observation_normalization": "loaded with actor",
        "critic": "fresh", "optimizer": "fresh",
        "iteration_start": 0, "common_step_counter_start": 0,
        "action_std_override": options.warmstart_action_std,
    }
    return loaded, initialization, options.warmstart_action_std, options.push_quiet_tail_s, None


def validate_stage_resume(task_id, cfg, parent):
    """Check the whole parent configuration and the physical asset fingerprints."""
    from mjlab_microduck.recovery_resume import TEACHER_TASK
    from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import RECIPE_VERSION
    if task_id != TEACHER_TASK:
        raise ValueError("--resume-checkpoint is only supported for the recovery teacher")
    if parent["recovery_recipe"].get("recipe_version") != RECIPE_VERSION:
        raise ValueError("Parent curriculum recipe differs from the current timed-stage recipe")
    expected = {field.name:parent[field.name] for field in dataclasses.fields(cfg)}
    allowed = {"agent.max_iterations","agent.run_name","agent.resume","agent.load_run","agent.load_checkpoint",
               "env.events.push_robot.func.callable","env.events.push_robot.params.quiet_tail_s"}
    unexpected = [item["path"] for item in config_differences(expected,json_config(cfg))
                  if item["path"] not in allowed]
    if unexpected:
        raise ValueError(f"Undeclared stage resume config changes: {unexpected}")
    parameter = parent["actuator_model"]
    if hashlib.sha256(Path(parameter["parameter_path"]).read_bytes()).hexdigest()!=parameter["sha256"]:
        raise ValueError("BAM parameter file differs from the parent run")
    from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import RESET_CATALOG
    if hashlib.sha256(RESET_CATALOG.read_bytes()).hexdigest()!=parent["recovery_recipe"]["reset_catalog_sha256"]:
        raise ValueError("Recovery reset catalog differs from the parent run")


def load_warmstart_actor(runner, loaded, action_std=None, strict=True):
    """Transfer a trusted checkpoint's actor; deliberately bypass env-state load."""
    import torch
    state = dict(loaded["actor_state_dict"])
    for old, new in [("std", "distribution.std_param"),
                     ("log_std", "distribution.log_std_param")]:
        if old in state:
            state[new] = state.pop(old)
    if action_std is not None:
        if "distribution.std_param" in state:
            state["distribution.std_param"] = torch.full_like(state["distribution.std_param"], action_std)
        elif "distribution.log_std_param" in state:
            state["distribution.log_std_param"] = torch.full_like(state["distribution.log_std_param"], math.log(action_std))
        else:
            raise ValueError("Checkpoint has no supported Gaussian std parameter")
    runner.alg.load({"actor_state_dict": state}, load_cfg={
        "actor": True, "critic": False, "optimizer": False,
        "iteration": False, "rnd": False,
    }, strict=strict)
    runner.current_learning_iteration = 0
    runner.env.unwrapped.common_step_counter = 0
    return {}


def main():
    loaded, initialization, action_std, quiet_tail, parent_effective = parse_initialization_options()
    stage_resume = initialization is not None and initialization["mode"] == "ppo_stage_resume"
    mixed_resume = initialization is not None and initialization["mode"] == "mixed_full_resume"
    walking_resume = initialization is not None and initialization["mode"] == "walking_full_resume"
    from mjlab.scripts import train as trainer
    from mjlab.tasks.registry import load_runner_cls

    original_run_train = trainer.run_train

    def web_run_train(task_id, cfg, log_dir):
        nonlocal loaded, initialization, stage_resume, mixed_resume, quiet_tail, parent_effective
        if cfg.agent.resume and initialization is None:
            if task_id not in {"Mjlab-StandUp-Flat-XgoDuck-Teacher", "Mjlab-VelStand-Flat-XgoDuck"} or cfg.wandb_run_path is not None:
                raise ValueError("This Web entry supports local teacher resume; cross-task actor transfer uses --warmstart-checkpoint")
            from mjlab.utils.os import get_checkpoint_path
            checkpoint = get_checkpoint_path(Path(log_dir).parent,cfg.agent.load_run,cfg.agent.load_checkpoint)
            if task_id == "Mjlab-VelStand-Flat-XgoDuck":
                from mjlab_microduck.recovery_resume import prepare_mixed_resume
                loaded,initialization,parent_effective = prepare_mixed_resume(checkpoint)
                mixed_resume = True
            else:
                from mjlab_microduck.recovery_resume import prepare_resume
                loaded,initialization,parent_effective = prepare_resume(checkpoint,quiet_tail_s=quiet_tail)
                quiet_tail = initialization["push_quiet_tail_s"]
                stage_resume = True
        config_changes = None
        if walking_resume:
            from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import configure_walking_resume
            cfg=configure_walking_resume(cfg,initialization,parent_effective)
            config_changes={'env':config_differences(parent_effective['env'],json_config(cfg.env)),
                            'agent':config_differences(parent_effective['agent'],json_config(cfg.agent))}
        if stage_resume or mixed_resume:
            explicit = {token.split("=",1)[0] for token in sys.argv if token.startswith("--")}
            locked = {"--agent.seed":(cfg.agent.seed,parent_effective["agent"]["seed"]),
                      "--agent.save-interval":(cfg.agent.save_interval,parent_effective["agent"]["save_interval"]),
                      "--agent.logger":(cfg.agent.logger,parent_effective["agent"]["logger"]),
                      "--env.scene.num-envs":(cfg.env.scene.num_envs,parent_effective["env"]["scene"]["num_envs"])}
            for flag,(given,source) in locked.items():
                if flag in explicit and given!=source:
                    raise ValueError(f"Stage resume must inherit {flag}={source}")
            cfg, config_changes = build_resume_config(
                cfg,parent_effective,iterations=cfg.agent.max_iterations,
                run_name=cfg.agent.run_name,quiet_tail_s=None if mixed_resume else quiet_tail,
                source_run_dir=Path(initialization["checkpoint"]).parent,
            )
            cfg.agent.load_checkpoint = "^"+re.escape(Path(initialization["checkpoint"]).name)+"$"
            if mixed_resume and initialization.get("flat_tracking_refinement"):
                from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import apply_tracking_refinement
                apply_tracking_refinement(cfg.env)
            original_fields = {field.name:parent_effective[field.name] for field in dataclasses.fields(cfg)}
            config_changes = config_differences(original_fields,json_config(cfg))
            if stage_resume:
                validate_stage_resume(task_id,cfg,parent_effective)
            else:
                allowed = {"agent.max_iterations", "agent.run_name", "agent.resume", "agent.load_run", "agent.load_checkpoint"}
                if initialization.get("flat_tracking_refinement"):
                    allowed.update({"env.rewards.relative_linear_velocity", "env.rewards.relative_angular_velocity"})
                unexpected = [item["path"] for item in config_changes if item["path"] not in allowed]
                if unexpected:
                    raise ValueError(f"Undeclared mixed resume changes: {unexpected}")
            from mjlab.utils.os import get_checkpoint_path
            selected = get_checkpoint_path(Path(initialization["checkpoint"]).parent.parent,
                                           cfg.agent.load_run,cfg.agent.load_checkpoint)
            if selected.resolve()!=Path(initialization["checkpoint"]):
                raise ValueError("Official checkpoint selector did not resolve the requested checkpoint")
        if initialization is not None:
            if cfg.wandb_run_path is not None:
                raise ValueError("Local checkpoint initialization cannot be combined with wandb_run_path")
            cfg.agent.resume = True
        if task_id == "Mjlab-StandUp-Flat-XgoDuck-Teacher" and not stage_resume:
            # Bind PPO iteration deadlines before freezing the Web config.
            rollout_steps = cfg.agent.num_steps_per_env
            cfg.env.curriculum["recovery_teacher"].params.update(
                steps_per_iteration=rollout_steps, window_steps=100*rollout_steps,
                min_stage_steps=200*rollout_steps,
            )
        if quiet_tail is not None and not stage_resume:
            if task_id != "Mjlab-StandUp-Flat-XgoDuck-Teacher":
                raise ValueError("--push-quiet-tail-s is only supported for the recovery teacher")
            if quiet_tail > 0:
                from mjlab_microduck.tasks import mdp
                push_cfg = cfg.env.events["push_robot"]
                push_cfg.func = mdp.recovery_teacher_push_with_quiet_tail
                push_cfg.params["quiet_tail_s"] = quiet_tail
        workspace = Path(__file__).resolve().parents[1]
        stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d_%H-%M-%S")
        name = stamp + ("_" + cfg.agent.run_name if cfg.agent.run_name else "")
        directory = (Path(initialization["checkpoint"]).parent.parent if stage_resume or mixed_resume else Path(log_dir).parent) / name
        directory.mkdir(parents=True, exist_ok=False)
        # The single-GPU trainer sets both seeds to agent.seed before env creation.
        cfg.env.seed = cfg.agent.seed
        effective = json_config(cfg)
        effective["config_mapping_orders"] = mapping_orders(json_config(cfg))
        effective["task_id"] = task_id
        fresh_start = 1 if task_id in (
            'Mjlab-SitStand-Flat-XgoDuck', 'Mjlab-FlamingoCycleGentle-Flat-XgoDuck',
            'Mjlab-Flamingo-Flat-XgoDuck', 'Mjlab-FlamingoCycle-Flat-XgoDuck',
        ) else 0
        effective["initialization"] = initialization or {"mode": "random", "iteration_start": fresh_start}
        if initialization and initialization.get("flat_tracking_refinement"):
            effective["tracking_refinement"] = {
                "relative_mapping": "rho/(1+rho), rho=absolute_error/target_magnitude",
                "min_command": .05, "ramp_s": .5,
                "weights": {"relative_linear_velocity": -.3, "relative_angular_velocity": -.5},
                "gate": "not recovering; finite state; original completion height and tilt",
                "source_evaluation": "model_4000: xy MAPE 79.24%, yaw MAPE 57.67%"}
        if stage_resume or mixed_resume or walking_resume:
            effective["resume_config_changes"] = config_changes
        effective["runtime"] = {"cuda_visible_devices": os.environ.get("CUDA_VISIBLE_DEVICES"),
                                "evaluation_cuda_visible_devices":os.environ.get('MICRODUCK_EVALUATION_GPU',os.environ.get('CUDA_VISIBLE_DEVICES')),
                                "evaluation_completed_offset":int(os.environ.get('MICRODUCK_EVALUATION_COMPLETED_OFFSET','0')),
                                "pid": os.getpid(),
                                "initial_episode_length_randomization":
                                    initialization["initial_episode_length_randomization"] if stage_resume or mixed_resume or walking_resume else True}
        revision_files = [
            workspace / "src/mjlab_microduck/tasks/__init__.py",
            workspace / "src/mjlab_microduck/tasks/microduck_velocity_env_cfg.py",
            workspace / "src/mjlab_microduck/tasks/xgoduck_velocity_env_cfg.py",
            workspace / "src/mjlab_microduck/robot/xgoduck_constants.py",
        ]
        revision_files.extend([
            workspace / "src/mjlab_microduck/tasks/mdp.py",
            workspace / "src/mjlab_microduck/tasks/symmetry.py",
            workspace / "src/mjlab_microduck/actuator/friction_dr_bam.py",
            workspace / "scripts/train_velocity.py",
            workspace / "src/mjlab_microduck/recovery_resume.py",
            workspace / "src/mjlab_microduck/frozen_config.py",
        ])
        if task_id == 'Mjlab-FlamingoCycleGentle-Flat-XgoDuck':
            from mjlab_microduck.tasks.xgoduck_flamingo_env_cfg import GEOMETRY, SOURCE_CONFIG
            revision_files.extend([
                workspace/'src/mjlab_microduck/tasks/xgoduck_flamingo_env_cfg.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_mdp.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_standing.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_xgoduck_geometry.json',
                workspace/'src/mjlab_microduck/robot/xgoduck/robot_allcollisions.xml',
                SOURCE_CONFIG,
            ])
            effective['flamingo_adaptation'] = {
                'source_task':'Mjlab-FlamingoCycleGentle-Flat-MicroDuck',
                'source_config_sha256':hashlib.sha256(SOURCE_CONFIG.read_bytes()).hexdigest(),
                'local_reward_implementation':'home_shape_reconstruction_v1',
                'geometry':GEOMETRY,
                'support_diagnostic':'per_control_step_command_attainment_not_episode_success',
                'success_curriculum_gate':False,
            }
            effective['posture_command'] = {
                'name':'twist', 'encoding':'flamingo_flag_side',
                'stand':[0.,0.,0.], 'right_support':[1.,1.,0.],
                'left_support':[1.,-1.,0.], 'target_ramp_s':1.5,
            }
        if task_id == 'Mjlab-Flamingo-Flat-XgoDuck':
            revision_files.extend([
                workspace/'src/mjlab_microduck/tasks/xgoduck_flamingo_hold_env_cfg.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_hold_mdp.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_mdp.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_xgoduck_geometry.json',
                workspace/'src/mjlab_microduck/robot/xgoduck/robot_allcollisions.xml',
            ])
            effective['flamingo_hold'] = {
                'source_task': 'Mjlab-Flamingo-Flat-MicroDuck',
                'source_commit': '4757d6aed51ff059232a66cdb8a4ee3a77fa2ce8',
                'stance': 'right',
                'metric': 'Episode_Metrics/right_support_clear_fraction',
            }
        if task_id == 'Mjlab-FlamingoCycle-Flat-XgoDuck':
            from mjlab_microduck.tasks.xgoduck_flamingo_cycle_env_cfg import GEOMETRY, GEOMETRY_FILE
            revision_files.extend([
                workspace/'src/mjlab_microduck/tasks/xgoduck_flamingo_cycle_env_cfg.py',
                workspace/'src/mjlab_microduck/tasks/xgoduck_flamingo_hold_env_cfg.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_hold_mdp.py',
                workspace/'src/mjlab_microduck/tasks/flamingo_mdp.py',
                GEOMETRY_FILE,
                workspace/'src/mjlab_microduck/robot/xgoduck/robot_allcollisions.xml',
            ])
            effective['flamingo_cycle'] = {
                'source_task': 'Mjlab-FlamingoCycle-Flat-MicroDuck',
                'source_commit': '4757d6aed51ff059232a66cdb8a4ee3a77fa2ce8',
                'clearance_reward_form': 'linear_to_reference_capped_with_single_support',
                'approved_pose_preview': GEOMETRY['preview'],
                'swing_foot_site_target_m': cfg.env.rewards['swing_foot_clear'].params['target'],
                'swing_foot_site_overshoot_upper_m': cfg.env.rewards['swing_height_overshoot'].params['upper_height_m'],
            }
            effective['posture_command'] = {
                'name':'twist', 'encoding':'flamingo_flag_side',
                'stand':[0.,0.,0.], 'right_support':[1.,1.,0.], 'left_support':[1.,-1.,0.],
                'target_ramp_s': cfg.env.commands['twist'].ramp_s,
            }
        if task_id == 'Mjlab-SitStand-Flat-XgoDuck':
            revision_files.extend([
                workspace / 'src/mjlab_microduck/tasks/xgoduck_sitstand_env_cfg.py',
                workspace / 'src/mjlab_microduck/tasks/microduck_sitstand_env_cfg.py',
            ])
            effective['posture_command'] = {
                'name': 'twist', 'stand': [0., 0., 0.], 'sit': [1., 0., 0.],
                'target_ramp_s': cfg.env.commands['twist'].ramp_s,
                'sit_z': cfg.env.commands['twist'].sit_z,
                'stand_z': cfg.env.commands['twist'].stand_z,
            }
        if task_id == 'Mjlab-Velocity-Flat-XgoDuck-Teacher':
            from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import CATEGORIES
            if not walking_resume:
                raise ValueError('Walking teacher requires native full learner resume')
            source=parent_effective
            window_cfg=cfg.env.rewards['window_displacement_tracking']
            effective['walking_teacher_profile']={
                'source_run':str(Path(initialization['checkpoint']).parent),
                'source_checkpoint_sha256':initialization['checkpoint_sha256'],
                'profile':'ordinary_xgoduck_velocity',
                'evaluation_categories':list(CATEGORIES),
                'evaluation':cfg.agent.evaluation_cfg,
                'tracking_reward':'original native linear/angular velocity rewards; weights 2/2',
                'translation_corridor':{
                    'reward':json_config(cfg.env.rewards.get('pure_translation_corridor')),
                    'anchor':'actual position and command direction at each command start, fixed in world',
                    'reset':'new command_counter, turn, stop, invalid state or episode reset',
                    'command_identity':'one fixed strip until next command; resample starts a new strip even if values match',
                    'cost':('exp((max(abs(cross_track)-half_width_m,0)/transition_m)^2)-1'
                        if cfg.env.rewards['pure_translation_corridor'].params.get('cost_mode')=='exponential'
                        else '1-exp(-(max(abs(cross_track)-half_width_m,0)/transition_m)^2)'),
                    'termination':json_config(cfg.env.terminations.get('corridor_penalty_limit')),
                    'time_normalization':'native weight * step_dt'},
                'window_reward':{**json_config(window_cfg.params),'weight':window_cfg.weight,
                    'pure_translation_weight':window_cfg.weight*window_cfg.params.get('pure_translation_scale',1.),
                    'pure_translation_condition':'norm(command_xy)>=min_command and abs(command_yaw)<=1e-6',
                    'initial_heading_penalty':json_config(cfg.env.rewards.get('initial_heading_drift')),
                    'initial_heading_anchor':('held through continuous pure translation; release on turn/stop/reset'
                        if 'initial_heading_drift' in cfg.env.rewards else None),
                    'positive_only':True,
                    'anchor':'actual position and heading at EVERY window start',
                    'cadence':'complete same-command windows; discard partial windows on reset/command change',
                    'time_normalization':'one window score * duration / step_dt, then native weight * step_dt'},
                'learning_rate_start':initialization.get('learning_rate_start'),
                'initial_checkpoint_semantics':f"model_{initialization['checkpoint_iteration']}.pt preserves the exact loaded learner; next update is {initialization['iteration_start']}"}
            effective['source_config_changes']={
                'env':config_differences(source['env'],effective['env']),
                'agent':config_differences(source['agent'],effective['agent'])}
            revision_files.extend([workspace/'src/mjlab_microduck/tasks/xgoduck_walking_teacher_env_cfg.py',
                workspace/'src/mjlab_microduck/walking_runner.py',workspace/'src/mjlab_microduck/walking_telemetry.py',
                workspace/'src/mjlab_microduck/walking_evaluation.py'])
        if task_id == "Mjlab-VelStand-Flat-XgoDuck":
            from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import RECIPE_VERSION, RECOVERY_CRITERIA, COURSE, RESET_CATALOG
            from mjlab_microduck.tasks.teacher_guidance import teacher_identities
            revision_files.extend([
                workspace / "src/mjlab_microduck/tasks/xgoduck_velstand_env_cfg.py",
                workspace / "src/mjlab_microduck/tasks/microduck_velstand_env_cfg.py",
                workspace / "src/mjlab_microduck/robot/xgoduck/robot_allcollisions.xml",
                workspace / "src/mjlab_microduck/tasks/teacher_guidance.py",
                workspace / "src/mjlab_microduck/mixed_evaluation.py", RESET_CATALOG,
            ])
            effective["recovery_recipe"] = {
                "reference_record": "recovery-reference-94328f5",
                "source_provenance_path": "/home/renatus/microduck-sim-feetch-czq-archive/2026-10-11_rename_recovery_teacher/SOURCE_PROVENANCE.json",
                "source_commit": "94328f5b43c8ac825c90f0e564e7d1b926cd770d",
                "recipe_version": RECIPE_VERSION,
                "teachers": teacher_identities(cfg.agent.algorithm.bc_cfg),
                "training": "PPO with frozen walking/recovery teachers",
                "course": COURSE, "promotion": "new-run iteration schedule; no success gate",
                "success_criteria": RECOVERY_CRITERIA,
                "evaluation": cfg.agent.evaluation_cfg,
                "reset_catalog_sha256": hashlib.sha256(RESET_CATALOG.read_bytes()).hexdigest(),
                "local_adaptations": ["shared 0.5s recovery completion", "one bounty per episode",
                    "catalog reset starts", "single 0.14m/s horizontal push", "independent deterministic assessment"],
            }
        if task_id == "Mjlab-StandUp-Flat-XgoDuck-Teacher":
            from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import (
                RESET_CATALOG, REFERENCE_COMMIT,
                RECIPE_VERSION,
            )
            revision_files.extend([
                workspace / "src/mjlab_microduck/tasks/xgoduck_recovery_teacher_env_cfg.py",
                workspace / "src/mjlab_microduck/tasks/microduck_standup_env_cfg.py",
                workspace / "src/mjlab_microduck/robot/xgoduck/robot_allcollisions.xml",
                workspace / "scripts/build_recovery_reset_catalog.py", RESET_CATALOG,
            ])
            effective["recovery_recipe"] = {
                "reference_record": "recovery-reference-94328f5",
                "source_provenance_path": "/home/renatus/microduck-sim-feetch-czq-archive/2026-10-11_rename_recovery_teacher/SOURCE_PROVENANCE.json",
                "source_commit": REFERENCE_COMMIT,
                "training": "separate recovery teacher, PPO stage continuation" if stage_resume else "separate recovery teacher, PPO from scratch",
                "recipe_version": RECIPE_VERSION,
                "local_adaptation": "2000-iteration early stages; sampled success windows later; varied posture targets; staged pushes/DR; XgoDuck geometry/BAM",
                "stages": json_config(cfg.env.curriculum["recovery_teacher"].params["stages"]),
                "success_criteria": json_config(cfg.env.metrics["recovery_teacher_success"].params),
                "steps_per_iteration": cfg.agent.num_steps_per_env,
                "push_quiet_tail_s": cfg.env.events["push_robot"].params.get("quiet_tail_s",0.),
                "reset_catalog_sha256": hashlib.sha256(RESET_CATALOG.read_bytes()).hexdigest(),
            }
        robot_cfg = cfg.env.scene.entities["robot"]
        actuator_cfg = robot_cfg.articulation.actuators[0]
        parameter_path = Path(actuator_cfg.json_path)
        parameter_bytes = parameter_path.read_bytes()
        actuator_commit = "326d77a1122870bdefa2c36403937502c958e69c"
        if task_id == "Mjlab-Velocity-Flat-Feetch":
            from mjlab_microduck.actuator.hd1910_bam import FTSERVO_BAM_COMMIT
            actuator_commit = FTSERVO_BAM_COMMIT
            revision_files.extend([
                workspace / "src/mjlab_microduck/tasks/feetch_velocity_env_cfg.py",
                workspace / "src/mjlab_microduck/robot/feetch_constants.py",
                workspace / "src/mjlab_microduck/actuator/hd1910_bam.py",
            ])
        effective["actuator_model"] = {
            "parameter_path": str(parameter_path),
            "sha256": hashlib.sha256(parameter_bytes).hexdigest(),
            "parameters": json.loads(parameter_bytes),
            "source_commit": actuator_commit,
        }
        revision_files.append(parameter_path)
        revision = hashlib.sha256(b"".join(path.read_bytes() for path in revision_files)).hexdigest()
        record = begin_run(
            directory, task_id=task_id, policy_name=cfg.agent.run_name,
            experiment_name=cfg.agent.experiment_name, algorithm="PPO",
            effective_config=effective,
            start_index=initialization["iteration_start"] if initialization else fresh_start,
            planned_iterations=cfg.agent.max_iterations,
            task_config_revision=revision,
            source={"repo_path": str(workspace), "git_commit": None,
                    "model_source_commit": "326d77a1122870bdefa2c36403937502c958e69c",
                    "actuator_source_commit": actuator_commit},
            resume=initialization,
        )
        update_launch_metadata(directory.resolve(), record, "starting")
        print(f"[web-log] Manifest: {directory.resolve() / 'manifest.json'}", flush=True)
        try:
            service = runpy.run_path('/home/renatus/rl-training-ui/integration/tensorboard_service.py')
            binding = service['start_tensorboard'](workspace, directory, record['run_id'])
            print(f"[tensorboard] Auto service: {directory.resolve() / 'tensorboard.json'}; "
                  f"Web path: {binding['proxy_url']}", flush=True)
        except Exception as error:
            print(f"[tensorboard] Service could not start; training continues: {error}", flush=True)
        runner_cls = load_runner_cls(task_id)
        original_learn = runner_cls.learn
        original_load = runner_cls.load
        original_checkpoint_lookup = trainer.get_checkpoint_path

        def initialization_load(runner, path, load_cfg=None, strict=True, map_location=None):
            if mixed_resume:
                return original_load(runner, path, load_cfg, strict, map_location)
            if stage_resume or mixed_resume:
                from mjlab_microduck.recovery_resume import load_stage_resume
                result = load_stage_resume(runner,path,initialization,strict=strict,
                                           map_location=map_location,native_load=original_load)
                restored = initialization["curriculum_state"]
                print(f"[stage-resume] Iteration {initialization['iteration_start']}, "
                      f"stage {restored['stage']}; actor/critic/optimizer restored; "
                      f"quiet tail={quiet_tail}s; fresh episode/window", flush=True)
                return result
            if walking_resume:
                result = original_load(runner,path,load_cfg,strict,map_location)
                expected_lr = initialization['learning_rate_start']
                assert runner.current_learning_iteration==initialization['iteration_start']
                assert math.isclose(runner.alg.learning_rate,expected_lr,rel_tol=1e-12)
                assert all(math.isclose(group['lr'],expected_lr,rel_tol=1e-12)
                           for group in runner.alg.optimizer.param_groups)
                assert len(runner.alg.optimizer.state)==len(loaded['optimizer_state_dict']['state'])
                print(f"[walking-resume] Native actor/critic/Adam/normalizers loaded: {path}; "
                      f"iteration={runner.current_learning_iteration}, lr={expected_lr}, "
                      f"optimizer_states={len(runner.alg.optimizer.state)}; "
                      f"native curriculum step={runner.env.unwrapped.common_step_counter}",flush=True)
                return result
            result = load_warmstart_actor(runner, loaded, action_std, strict)
            print(f"[warmstart] Actor + normalizer: {initialization['checkpoint']}; "
                  f"critic/optimizer/iteration/curriculum fresh; std override={action_std}", flush=True)
            return result

        def tracked_learn(runner, *args, **kwargs):
            assert runner.current_learning_iteration == record["iteration"]["start_index"]
            if stage_resume or walking_resume:
                kwargs["init_at_random_ep_len"] = initialization["initial_episode_length_randomization"]
            mark_state(directory, record["run_id"], "running")
            update_launch_metadata(directory.resolve(), record, "running")
            try:
                return original_learn(runner, *args, **kwargs)
            except BaseException:
                if getattr(runner.logger,'writer',None) is not None:
                    runner.logger.stop_logging_writer()
                raise

        def stopped(_signum, _frame):
            raise KeyboardInterrupt("Training stopped by signal")

        previous_term = signal.signal(signal.SIGTERM, stopped)
        runner_cls.learn = tracked_learn
        if initialization is not None:
            runner_cls.load = initialization_load
            if not stage_resume and not mixed_resume:
                trainer.get_checkpoint_path = lambda *_args, **_kwargs: Path(initialization["checkpoint"])
        try:
            original_run_train(task_id, cfg, directory)
        except KeyboardInterrupt:
            mark_state(directory, record["run_id"], "stopped")
            update_launch_metadata(directory.resolve(), record, "stopped")
            raise
        except BaseException:
            mark_state(directory, record["run_id"], "failed")
            update_launch_metadata(directory.resolve(), record, "failed")
            raise
        else:
            mark_state(directory, record["run_id"], "completed")
            update_launch_metadata(directory.resolve(), record, "completed")
        finally:
            runner_cls.learn = original_learn
            runner_cls.load = original_load
            trainer.get_checkpoint_path = original_checkpoint_lookup
            signal.signal(signal.SIGTERM, previous_term)

    trainer.run_train = web_run_train
    trainer.main()


if __name__ == "__main__":
    main()
