"""Register flat walking and XgoDuck walking/recovery tasks in this workspace."""

from mjlab_microduck.train_hook import maybe_submit_to_hf_jobs

maybe_submit_to_hf_jobs()

from mjlab.tasks import registry as _task_registry
from mjlab.tasks.registry import register_mjlab_task
from mjlab.tasks.velocity.rl import VelocityOnPolicyRunner


class MicroduckOnPolicyRunner(VelocityOnPolicyRunner):
    def __init__(self, env, train_cfg: dict, log_dir=None, device="cpu", **kwargs):
        super().__init__(env, train_cfg, log_dir, device, **kwargs)
        # resolve_symmetry_config injects _env into train_cfg["algorithm"]["symmetry_cfg"]
        # in-place, sharing the same dict object with self.alg.symmetry.  Replace the
        # train_cfg reference with a copy that omits _env so dump_yaml can serialize the
        # config (MjSpec is not picklable), without touching the PPO's internal reference.
        alg = train_cfg.get("algorithm", {})
        sym = alg.get("symmetry_cfg") if isinstance(alg, dict) else None
        if isinstance(sym, dict) and "_env" in sym:
            alg["symmetry_cfg"] = {k: v for k, v in sym.items() if k != "_env"}

    def save(self, path: str, infos=None):
        from mjlab_microduck.recovery_resume import capture_curriculum
        curriculum = (capture_curriculum(self.env.unwrapped)
                      if "recovery_teacher" in self.env.unwrapped.cfg.curriculum else None)
        if curriculum is not None:
            infos = {**(infos or {}), "recovery_teacher": curriculum}
        super().save(path, infos)


class JointOnPolicyRunner(MicroduckOnPolicyRunner):
    """Native training/save loop, with independent assessments at saved checkpoints."""
    ASSESSMENT_MODULE = 'mjlab_microduck.mixed_evaluation'
    ASSESSMENT_NAMESPACE = 'Metrics/independent_recovery'

    def __init__(self, env, train_cfg, log_dir=None, device="cpu", **kwargs):
        from copy import deepcopy
        self._assessment_cfg = deepcopy(train_cfg["evaluation_cfg"])
        self._assessment_actor_cfg = deepcopy(train_cfg["actor"])
        self._assessment_env_cfg = deepcopy(env.unwrapped.cfg)
        self._last_assessment = -1
        self._assessment_queue = []
        self._assessment_process = None
        self._assessment_checkpoint = None
        super().__init__(env, train_cfg, log_dir, device, **kwargs)
        original_log = self.logger.log
        def log_with_observations(*args, **kw):
            original_log(*args, **kw)
            iteration = kw["it"]
            self._poll_assessment(iteration)
            from mjlab_microduck.mixed_evaluation import live_metrics
            if self.logger.writer is not None:
                for name, value in live_metrics(self.env.unwrapped).items():
                    self.logger.writer.add_scalar(name, value, iteration)
        self.logger.log = log_with_observations

    def _poll_assessment(self, iteration):
        import json
        import os
        from pathlib import Path
        import subprocess
        from importlib import import_module
        publish_report = import_module(self.ASSESSMENT_MODULE).publish_report
        process = self._assessment_process
        if process is not None and process.poll() is not None:
            checkpoint = Path(self._assessment_checkpoint)
            step = int(checkpoint.stem.split("_")[-1])
            output = checkpoint.parent/"evaluations"/f"model_{step}.json"
            if process.returncode == 0 and output.is_file():
                report = json.loads(output.read_text())
                publish_report(report, self.logger.writer, step)
                self._last_assessment = step
                print(f"[assessment] Completed checkpoint {step}: {report['overall']}", flush=True)
            else:
                self.logger.writer.add_scalar(self.ASSESSMENT_NAMESPACE+"/evaluation_failed", 1, step)
                print(f"[assessment] Checkpoint {step} failed (exit {process.returncode}); training continues; see evaluations/model_{step}.log", flush=True)
            self._assessment_process = self._assessment_checkpoint = None
        if self._assessment_process is None and self._assessment_queue:
            checkpoint = Path(self._assessment_queue.pop(0))
            step = int(checkpoint.stem.split("_")[-1])
            workspace = Path(__file__).resolve().parents[3]
            directory = checkpoint.parent/"evaluations"
            directory.mkdir(exist_ok=True)
            assessment_env=os.environ.copy()
            assessment_gpu=assessment_env.get('MICRODUCK_EVALUATION_GPU')
            if assessment_gpu is not None:
                assessment_env['CUDA_VISIBLE_DEVICES']=assessment_gpu
            assessment_device='cuda:0' if assessment_gpu is not None else self.device
            command = ["/home/renatus/mjlab/mjlab.sh", str(workspace), "python", "-u", "-B",
                       "-m", self.ASSESSMENT_MODULE, "--checkpoint", str(checkpoint),
                       "--run-directory", str(checkpoint.parent), "--device", assessment_device]
            with (directory/f"model_{step}.log").open("w") as log:
                self._assessment_process = subprocess.Popen(command, cwd=workspace,
                    stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                    env=assessment_env, start_new_session=True)
            self._assessment_checkpoint = str(checkpoint)
            print(f"[assessment] Background checkpoint {step}, PID {self._assessment_process.pid}, "
                  f"physical GPU {assessment_env.get('CUDA_VISIBLE_DEVICES','inherited')}; training continues", flush=True)

    def learn(self, *args, **kwargs):
        try:
            return super().learn(*args, **kwargs)
        finally:
            # Stop only this runner's child when the owning training exits.
            process = self._assessment_process
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except __import__("subprocess").TimeoutExpired:
                    process.kill()
                    process.wait()

    def save(self, path, infos=None):
        from pathlib import Path
        infos = {**(infos or {}), "joint_course": {
            "common_step_counter": self.env.unwrapped.common_step_counter,
            "last_assessment_iteration": self._last_assessment,
        }}
        super().save(path, infos)
        iteration = self.current_learning_iteration
        if iteration > 0 and iteration % self._assessment_cfg["interval"] == 0 and iteration != self._last_assessment:
            checkpoint = str(Path(path).resolve())
            if checkpoint != self._assessment_checkpoint and checkpoint not in self._assessment_queue:
                self._assessment_queue.append(checkpoint)
            self._poll_assessment(iteration)

    def load(self, path, load_cfg=None, strict=True, map_location=None):
        result = super().load(path, load_cfg, strict, map_location)
        self._last_assessment = result.get("joint_course", {}).get("last_assessment_iteration", -1)
        if load_cfg is None or load_cfg.get("optimizer", False):
            # Native load restores the step counter after env construction.
            # Resample fresh episodes only after that counter is restored, so
            # the official reset curriculum applies the resumed distribution.
            self.env.unwrapped.episode_length_buf.zero_()
            self.env.unwrapped.reset()
        return result


from .xgoduck_velocity_env_cfg import XgoduckRlCfg, make_xgoduck_velocity_env_cfg

TASK_ID = "Mjlab-Velocity-Flat-XgoDuck"
FEETCH_TASK_ID = "Mjlab-Velocity-Flat-Feetch"
VELSTAND_TASK_ID = "Mjlab-VelStand-Flat-XgoDuck"
RECOVERY_TEACHER_TASK_ID = "Mjlab-StandUp-Flat-XgoDuck-Teacher"
WALKING_TEACHER_TASK_ID = "Mjlab-Velocity-Flat-XgoDuck-Teacher"
SITSTAND_TASK_ID = "Mjlab-SitStand-Flat-XgoDuck"
FLAMINGO_TASK_ID = "Mjlab-FlamingoCycleGentle-Flat-XgoDuck"
FLAMINGO_HOLD_TASK_ID = "Mjlab-Flamingo-Flat-XgoDuck"
FLAMINGO_CYCLE_TASK_ID = "Mjlab-FlamingoCycle-Flat-XgoDuck"
TASK_IDS = {TASK_ID, FEETCH_TASK_ID, VELSTAND_TASK_ID, RECOVERY_TEACHER_TASK_ID, WALKING_TEACHER_TASK_ID, SITSTAND_TASK_ID, FLAMINGO_TASK_ID, FLAMINGO_HOLD_TASK_ID, FLAMINGO_CYCLE_TASK_ID}

register_mjlab_task(
    task_id=TASK_ID,
    env_cfg=make_xgoduck_velocity_env_cfg(),
    play_env_cfg=make_xgoduck_velocity_env_cfg(play=True),
    rl_cfg=XgoduckRlCfg,
    runner_cls=MicroduckOnPolicyRunner,
)


from .feetch_velocity_env_cfg import FeetchRlCfg, make_feetch_velocity_env_cfg

register_mjlab_task(
    task_id=FEETCH_TASK_ID,
    env_cfg=make_feetch_velocity_env_cfg(),
    play_env_cfg=make_feetch_velocity_env_cfg(play=True),
    rl_cfg=FeetchRlCfg,
    runner_cls=MicroduckOnPolicyRunner,
)


from .xgoduck_velstand_env_cfg import XgoduckVelStandRlCfg, make_xgoduck_velstand_env_cfg

register_mjlab_task(
    task_id=VELSTAND_TASK_ID,
    env_cfg=make_xgoduck_velstand_env_cfg(),
    play_env_cfg=make_xgoduck_velstand_env_cfg(play=True),
    rl_cfg=XgoduckVelStandRlCfg,
    runner_cls=JointOnPolicyRunner,
)

from .xgoduck_recovery_teacher_env_cfg import (
    XgoduckRecoveryTeacherRlCfg, make_xgoduck_recovery_teacher_env_cfg,
)

register_mjlab_task(
    task_id=RECOVERY_TEACHER_TASK_ID,
    env_cfg=make_xgoduck_recovery_teacher_env_cfg(),
    play_env_cfg=make_xgoduck_recovery_teacher_env_cfg(play=True),
    rl_cfg=XgoduckRecoveryTeacherRlCfg,
    runner_cls=MicroduckOnPolicyRunner,
)


from .xgoduck_walking_teacher_env_cfg import WalkingTeacherRlCfg, make_walking_teacher_env_cfg
from mjlab_microduck.walking_runner import WalkingTeacherRunner

register_mjlab_task(
    task_id=WALKING_TEACHER_TASK_ID,
    env_cfg=make_walking_teacher_env_cfg(),
    play_env_cfg=make_walking_teacher_env_cfg(play=True),
    rl_cfg=WalkingTeacherRlCfg,
    runner_cls=WalkingTeacherRunner,
)


from .xgoduck_sitstand_env_cfg import XgoduckSitStandRlCfg, make_xgoduck_sitstand_env_cfg


class SitStandOnPolicyRunner(MicroduckOnPolicyRunner):
    """Count fresh native PPO updates from 1, so 10000 updates save model_10000."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_learning_iteration = 1


register_mjlab_task(
    task_id=SITSTAND_TASK_ID,
    env_cfg=make_xgoduck_sitstand_env_cfg(),
    play_env_cfg=make_xgoduck_sitstand_env_cfg(play=True),
    rl_cfg=XgoduckSitStandRlCfg,
    runner_cls=SitStandOnPolicyRunner,
)


from .xgoduck_flamingo_env_cfg import XgoduckFlamingoRlCfg, make_xgoduck_flamingo_env_cfg


class FlamingoOnPolicyRunner(MicroduckOnPolicyRunner):
    """Native PPO updates numbered 1..N, without rewriting checkpoint labels."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.current_learning_iteration = 1


register_mjlab_task(
    task_id=FLAMINGO_TASK_ID,
    env_cfg=make_xgoduck_flamingo_env_cfg(),
    play_env_cfg=make_xgoduck_flamingo_env_cfg(play=True),
    rl_cfg=XgoduckFlamingoRlCfg,
    runner_cls=FlamingoOnPolicyRunner,
)


from .xgoduck_flamingo_hold_env_cfg import XgoduckFlamingoHoldRlCfg, make_xgoduck_flamingo_hold_env_cfg

register_mjlab_task(
    task_id=FLAMINGO_HOLD_TASK_ID,
    env_cfg=make_xgoduck_flamingo_hold_env_cfg(),
    play_env_cfg=make_xgoduck_flamingo_hold_env_cfg(play=True),
    rl_cfg=XgoduckFlamingoHoldRlCfg,
    runner_cls=FlamingoOnPolicyRunner,
)


from .xgoduck_flamingo_cycle_env_cfg import XgoduckFlamingoCycleRlCfg, make_xgoduck_flamingo_cycle_env_cfg

register_mjlab_task(
    task_id=FLAMINGO_CYCLE_TASK_ID,
    env_cfg=make_xgoduck_flamingo_cycle_env_cfg(),
    play_env_cfg=make_xgoduck_flamingo_cycle_env_cfg(play=True),
    rl_cfg=XgoduckFlamingoCycleRlCfg,
    runner_cls=FlamingoOnPolicyRunner,
)


# mjlab auto-registers its built-in tasks while importing mjlab.tasks above.
# It has no public unregister API, so remove other entries from this process's
# registry. Shared package files and registries in other processes are untouched.
for _task_id in _task_registry.list_tasks():
    if _task_id not in TASK_IDS:
        del _task_registry._REGISTRY[_task_id]

from mjlab_microduck.play_hook import maybe_inject_latest_checkpoint

maybe_inject_latest_checkpoint()
