"""Start background training with Web metadata, or inspect teacher resume on CPU."""

import argparse
import fcntl
import json
import os
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path


WORKSPACE = Path(__file__).resolve().parents[1]
TASKS = (
    "Mjlab-StandUp-Flat-XgoDuck-Teacher",
    "Mjlab-Velocity-Flat-XgoDuck",
    "Mjlab-Velocity-Flat-Feetch",
    "Mjlab-VelStand-Flat-XgoDuck",
    "Mjlab-Velocity-Flat-XgoDuck-Teacher",
    "Mjlab-SitStand-Flat-XgoDuck",
    "Mjlab-FlamingoCycleGentle-Flat-XgoDuck",
    "Mjlab-Flamingo-Flat-XgoDuck",
    "Mjlab-FlamingoCycle-Flat-XgoDuck",
)


def positive(value):
    result = int(value)
    if result <= 0:
        raise argparse.ArgumentTypeError("must be positive")
    return result


def active_task_pids(task):
    pids = []
    for process in Path("/proc").iterdir():
        if not process.name.isdecimal():
            continue
        try:
            argv = process.joinpath("cmdline").read_bytes().split(b"\0")
            entry = b"scripts/train_velocity.py"
            absolute = str(WORKSPACE / "scripts/train_velocity.py").encode()
            if (entry in argv or absolute in argv) and task.encode() in argv:
                if process.joinpath("cwd").resolve() == WORKSPACE:
                    pids.append(int(process.name))
        except (OSError, RuntimeError):
            continue
    return sorted(pids)


def write_metadata(path, record):
    temporary = path.with_suffix(".json.pending")
    temporary.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
    os.replace(temporary, path)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--task", choices=TASKS, default=TASKS[0])
    parser.add_argument("--gpu", type=int, help="physical GPU index; inherit on resume, otherwise 1")
    parser.add_argument("--evaluation-gpu",type=int,help="physical GPU for independent assessments; default inherits or follows training")
    parser.add_argument("--num-envs", type=positive, help="inherit on resume, otherwise 4096")
    parser.add_argument("--iterations", type=positive, help="additional iterations; otherwise source budget or 10000")
    parser.add_argument("--save-interval", type=positive, help="inherit on resume, otherwise 250")
    parser.add_argument("--seed", type=int, help="inherit on resume, otherwise 42")
    parser.add_argument("--run-name", help="letters, numbers, underscore and hyphen only")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--resume-checkpoint", type=Path, help="native continuation of recovery teacher or mixed PPO/BC")
    source.add_argument("--warmstart-checkpoint", type=Path, help="actor-only initialization; mixed task defaults to model_3000.pt")
    parser.add_argument("--resume-log", type=Path, help="optional matching stdout log; normally found automatically")
    parser.add_argument("--push-quiet-tail-s", type=float, choices=(0.,1.5,2.),
                        help="last seconds without pushes; teacher resume defaults to 2")
    parser.add_argument("--inspect-resume", action="store_true",
                        help="print the checkpoint/stage plan on CPU, without starting training")
    parser.add_argument("--flat-tracking-refinement", action="store_true",
                        help="add the declared relative tracking costs on mixed-task resume")
    args = parser.parse_args(argv)
    if args.gpu is not None and args.gpu < 0:
        parser.error("--gpu must be nonnegative")
    if args.evaluation_gpu is not None and args.evaluation_gpu<0:
        parser.error("--evaluation-gpu must be nonnegative")
    if (args.resume_log or args.inspect_resume) and args.resume_checkpoint is None:
        parser.error("--resume-log and --inspect-resume require --resume-checkpoint")
    if args.resume_checkpoint is not None and args.task not in (TASKS[0], TASKS[3], TASKS[4]):
        parser.error("full resume is supported for recovery, mixed and walking teachers")
    if args.push_quiet_tail_s is not None and args.task != TASKS[0]:
        parser.error("quiet tail applies only to the recovery teacher")
    if args.flat_tracking_refinement and (args.task != TASKS[3] or args.resume_checkpoint is None):
        parser.error("tracking refinement requires a mixed-task --resume-checkpoint")
    return args


def inherit_launch_values(args,parent=None):
    """Read omitted launch controls from the source run, never current defaults."""
    values = {"num_envs":4096,"save_interval":250,"seed":42}
    flamingo = args.task == TASKS[6]
    flamingo_hold = args.task == TASKS[7]
    if parent is None and flamingo:
        values['save_interval'] = 1000
    if parent is None and (flamingo_hold or args.task == TASKS[8]):
        values['save_interval'] = 100
    if parent is not None:
        values.update(num_envs=parent["env"]["scene"]["num_envs"],
                      save_interval=parent["agent"]["save_interval"],seed=parent["agent"]["seed"])
    for key,value in values.items():
        given = getattr(args,key)
        if parent is not None and given is not None and given!=value:
            raise ValueError(f"Stage resume must inherit source {key}={value}")
        setattr(args,key,value if given is None else given)
    if args.iterations is None:
        args.iterations = parent["agent"]["max_iterations"] if parent else (5000 if flamingo_hold else 10000)
    if args.gpu is None:
        physical = parent["runtime"]["cuda_visible_devices"] if parent else "1"
        if not str(physical).isdecimal():
            raise ValueError("Cannot infer a single source physical GPU; specify --gpu")
        args.gpu = int(physical)
    if args.evaluation_gpu is None:
        physical=parent.get('runtime',{}).get('evaluation_cuda_visible_devices') if parent else None
        args.evaluation_gpu=int(physical) if str(physical).isdecimal() else args.gpu
    args.logger = parent["agent"]["logger"] if parent else "tensorboard"
    if args.logger!="tensorboard":
        raise ValueError("This Web launcher requires the source TensorBoard logger")
    return args


def main():
    args = parse_args()
    plan,parent = None,None
    if args.resume_checkpoint:
        if args.task == TASKS[4]:
            import mjlab.tasks
            from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import prepare_walking_resume
            _,plan,parent = prepare_walking_resume(args.resume_checkpoint)
        elif args.task == TASKS[3]:
            from mjlab_microduck.recovery_resume import prepare_mixed_resume
            _,plan,parent = prepare_mixed_resume(args.resume_checkpoint)
        else:
            from mjlab_microduck.recovery_resume import prepare_resume
            _,plan,parent = prepare_resume(args.resume_checkpoint,
                                          quiet_tail_s=args.push_quiet_tail_s,log_path=args.resume_log)
    elif args.task == TASKS[3] and args.warmstart_checkpoint is None:
        import mjlab.tasks
        from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import STUDENT_INITIAL
        args.warmstart_checkpoint = STUDENT_INITIAL
    elif args.task == TASKS[4] and args.warmstart_checkpoint is None:
        import mjlab.tasks
        from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import SOURCE_CHECKPOINT, prepare_walking_resume
        args.resume_checkpoint = SOURCE_CHECKPOINT
        _,plan,parent = prepare_walking_resume(SOURCE_CHECKPOINT)
    args = inherit_launch_values(args,parent)
    if args.inspect_resume:
        print(json.dumps(plan,ensure_ascii=False,indent=2))
        return
    names = {
        TASKS[0]: "recovery_teacher", TASKS[1]: "velocity",
        TASKS[2]: "feetch_velocity", TASKS[3]: "velstand",
        TASKS[4]: "walking_teacher",
        TASKS[5]: "sitstand",
        TASKS[6]: "flamingo_cycle_gentle",
        TASKS[7]: "flamingo_hold",
        TASKS[8]: "flamingo_cycle",
    }
    name = args.run_name or (
        f"czq_xgoduck_{names[args.task]}_{args.num_envs}env_"
        f"{args.iterations}iter_gpu{args.gpu}" + ("_resume" if args.resume_checkpoint else "")
    )
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        raise ValueError("invalid --run-name")
    logs = WORKSPACE / "run_logs"
    logs.mkdir(exist_ok=True)
    # Serialize launches so two concurrent invocations cannot start the same task.
    with (logs / ".launch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        running = active_task_pids(args.task)
        if running:
            raise RuntimeError(f"this task is already running in this workspace: PID {running}")
        now = datetime.now(timezone.utc)
        prefix = now.strftime("%Y-%m-%d_%H-%M-%S-%f") + "_" + name + "_web"
        metadata = logs / (prefix + ".json")
        stdout = logs / (prefix + ".log")
        command = [
            "/home/renatus/mjlab/mjlab.sh", str(WORKSPACE),
            "python", "-u", "-B", "scripts/train_velocity.py", args.task,
            "--env.scene.num-envs", str(args.num_envs),
            "--agent.max-iterations", str(args.iterations),
            "--agent.logger", args.logger,
            "--agent.save-interval", str(args.save_interval),
            "--agent.seed", str(args.seed), "--agent.run-name", name,
        ]
        if plan:
            command.extend(["--resume-checkpoint",plan["checkpoint"]])
            if args.flat_tracking_refinement:
                command.append("--flat-tracking-refinement")
            if "push_quiet_tail_s" in plan:
                command.extend(["--push-quiet-tail-s",str(plan["push_quiet_tail_s"])])
            if args.resume_log:
                command.extend(["--resume-log",str(args.resume_log.resolve())])
        elif args.warmstart_checkpoint is not None:
            command.extend(["--warmstart-checkpoint",str(args.warmstart_checkpoint.resolve(strict=True))])
        elif args.push_quiet_tail_s is not None:
            command.extend(["--push-quiet-tail-s",str(args.push_quiet_tail_s)])
        record = {
            "started_at": now.isoformat(), "pid": None,
            "workspace": str(WORKSPACE), "task_id": args.task,
            "role": names[args.task], "run_name": name,
            "num_envs": args.num_envs, "max_iterations": args.iterations,
            "physical_gpu_index": args.gpu,"evaluation_physical_gpu_index":args.evaluation_gpu,
            "evaluation_completed_offset":int(os.environ.get('MICRODUCK_EVALUATION_COMPLETED_OFFSET','0')), "seed": args.seed,
            "logger": args.logger, "save_interval": args.save_interval,
            "initialization": plan["mode"] if plan else "actor_only_warmstart" if args.warmstart_checkpoint else "random",
            "resume": plan or False,
            "flat_tracking_refinement": args.flat_tracking_refinement,
            "warmstart_checkpoint": str(args.warmstart_checkpoint) if args.warmstart_checkpoint else None,
            "push_quiet_tail_s": plan.get("push_quiet_tail_s",0.) if plan else args.push_quiet_tail_s or 0.,
            "command": command, "stdout_log": str(stdout),
            "status": "submitted", "web_manifest_schema_version": 1,
        }
        with metadata.open("x") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        environment = os.environ.copy()
        environment.update(CUDA_VISIBLE_DEVICES=str(args.gpu),
                           MICRODUCK_EVALUATION_GPU=str(args.evaluation_gpu),
                           PYTHONDONTWRITEBYTECODE="1",
                           WEB_TRAIN_LAUNCH_METADATA=str(metadata))
        try:
            with stdout.open("x") as output:
                process = subprocess.Popen(
                    command, cwd=WORKSPACE, env=environment,
                    stdin=subprocess.DEVNULL, stdout=output,
                    stderr=subprocess.STDOUT, start_new_session=True,
                )
            record["pid"] = process.pid
            write_metadata(metadata, record)
        except Exception as error:
            record.update(status="failed", launch_error=str(error))
            write_metadata(metadata, record)
            raise
    print(f"Submitted PID: {process.pid}")
    print(f"Metadata: {metadata}")
    print(f"Stdout: {stdout}")
    print("TensorBoard starts automatically for this run; open it from the Web training record.")
    print("Background process started; check metadata for status=running and run_directory.")


if __name__ == "__main__":
    main()
