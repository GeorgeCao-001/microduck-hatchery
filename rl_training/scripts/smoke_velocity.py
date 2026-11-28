"""Run the authorized first smoke test, storing all run output under /tmp.

Invoke manually via the shared mjlab launcher. This script is not run during
workspace setup. It starts GPU training: 64 environments, five iterations.
"""

import argparse
import importlib.util
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", default="Mjlab-Velocity-Flat-XgoDuck")
    source_options = parser.add_mutually_exclusive_group()
    source_options.add_argument("--warmstart-checkpoint", type=Path)
    source_options.add_argument("--resume-checkpoint", type=Path)
    parser.add_argument("--flat-tracking-refinement", action="store_true")
    args = parser.parse_args()
    import mjlab.tasks
    import mjlab_microduck.tasks
    from mjlab.tasks.registry import load_runner_cls, load_rl_cfg
    from mjlab.scripts import train as trainer
    workspace = Path(__file__).resolve().parents[1]
    output_root = Path(tempfile.mkdtemp(prefix="microduck-feetch-smoke-", dir="/tmp"))
    os.chdir(output_root)
    print(f"[smoke] Output directory: {output_root}", flush=True)
    sys.argv = [
        "train", args.task,
        "--env.scene.num-envs", "64",
        "--agent.max-iterations", "5",
        "--agent.logger", "tensorboard",
        "--agent.run-name", "czq_joint_smoke_gpu1",
    ]
    runner_cls = load_runner_cls(args.task)
    original_run_train = trainer.run_train
    if args.flat_tracking_refinement:
        if args.task != "Mjlab-VelStand-Flat-XgoDuck":
            parser.error("tracking refinement applies only to the mixed task")
        def refined_run_train(task_id, cfg, log_dir):
            from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import apply_tracking_refinement
            apply_tracking_refinement(cfg.env)
            return original_run_train(task_id, cfg, log_dir)
        trainer.run_train = refined_run_train
    original_load = runner_cls.load
    if args.warmstart_checkpoint or args.resume_checkpoint:
        import torch
        source = (args.warmstart_checkpoint or args.resume_checkpoint).resolve(strict=True)
        loaded = torch.load(source, map_location="cpu", weights_only=False)
        # Let the native checkpoint selector resolve a local smoke-only copy.
        boot = output_root/'logs/rsl_rl'/load_rl_cfg(args.task).experiment_name/'smoke_bootstrap'
        boot.mkdir(parents=True)
        shutil.copyfile(source, boot/"model.pt")
        spec = importlib.util.spec_from_file_location("smoke_warmstart", workspace/"scripts/train_velocity.py")
        entry = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(entry)
        if args.resume_checkpoint:
            from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import prepare_walking_resume, configure_walking_resume
            loaded,initialization,parent = prepare_walking_resume(source)
            def resumed_run_train(task_id,cfg,log_dir):
                cfg=configure_walking_resume(cfg,initialization,parent)
                cfg.env.scene.num_envs=64
                cfg.agent.load_run='^smoke_bootstrap$'
                cfg.agent.load_checkpoint='^'+re.escape('model.pt')+'$'
                return original_run_train(task_id,cfg,log_dir)
            trainer.run_train = resumed_run_train
        def warm_load(runner, path, load_cfg=None, strict=True, map_location=None):
            if args.resume_checkpoint:
                result = original_load(runner,path,load_cfg,strict,map_location)
                rate = initialization['learning_rate_start']
                assert runner.alg.learning_rate==rate
                assert all(group['lr']==rate for group in runner.alg.optimizer.param_groups)
                assert len(runner.alg.optimizer.state)==len(loaded['optimizer_state_dict']['state'])
                assert runner.current_learning_iteration==initialization['iteration_start']
                print(f"[smoke] Native full actor/critic/Adam loaded; lr={rate}; iteration={runner.current_learning_iteration}",flush=True)
                rewards=runner.env.unwrapped.cfg.rewards
                window=rewards['window_displacement_tracking']
                heading=rewards.get('initial_heading_drift')
                print(f"[smoke] Window weight={window.weight}; pure scale={window.params['pure_translation_scale']}; "
                      f"heading weight={heading.weight if heading else 0.}",flush=True)
                corridor=rewards.get('pure_translation_corridor')
                if corridor is not None:
                    print(f"[smoke] Corridor weight={corridor.weight}; params={corridor.params}; "
                          'one world-fixed line per command_counter',flush=True)
                return result
            entry.load_warmstart_actor(runner, loaded, strict=strict)
            print(f"[smoke] Student actor/normalizer/std loaded: {source}; fresh critic and optimizers", flush=True)
            return {}
        runner_cls.load = warm_load
        sys.argv.extend(["--agent.resume", "True", "--agent.load-run", "^smoke_bootstrap$",
                         "--agent.load-checkpoint", "^model\\.pt$"])
    try:
        trainer.main()
        if args.resume_checkpoint:
            baseline=list(output_root.rglob(f"model_{initialization['checkpoint_iteration']}.pt"))
            final=list(output_root.rglob(f"model_{initialization['checkpoint_iteration']+5}.pt"))
            assert len(baseline)==len(final)==1
            baseline_state=torch.load(baseline[0],map_location='cpu',weights_only=False)
            final_state=torch.load(final[0],map_location='cpu',weights_only=False)
            assert baseline_state['iter']==initialization['checkpoint_iteration']
            assert final_state['iter']==initialization['checkpoint_iteration']+5
            for key in ('actor_state_dict','critic_state_dict'):
                assert all(torch.equal(value,baseline_state[key][name]) for name,value in loaded[key].items())
            expected_steps=initialization['common_step_counter_start']+5*load_rl_cfg(args.task).num_steps_per_env
            assert final_state['infos']['env_state']['common_step_counter']==expected_steps
            print(f"[smoke] Exact loaded baseline {baseline_state['iter']}; final {final_state['iter']}; "
                  f"five updates verified by native common_step_counter={expected_steps}",flush=True)
        print("[smoke] PASS: five native PPO iterations completed", flush=True)
    finally:
        runner_cls.load = original_load
        trainer.run_train = original_run_train


if __name__ == "__main__":
    main()
