"""Continue the recovery teacher from checkpoint state and matching run logs.

This is stage continuation with fresh simulation episodes, not restoration of
physics, RNG streams or an unfinished sampling window. Imports are CPU-only.
"""

import hashlib
import json
import math
from pathlib import Path
import re

TEACHER_TASK = "Mjlab-StandUp-Flat-XgoDuck-Teacher"
MIXED_TASK = "Mjlab-VelStand-Flat-XgoDuck"
WORKSPACE = Path(__file__).resolve().parents[2]
PREFIX = "Curriculum/recovery_teacher/"


def prepare_mixed_resume(checkpoint):
    """Validate native PPO/BC state and the original frozen mixed-task config."""
    import torch
    from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import RECIPE_VERSION
    from mjlab_microduck.tasks.teacher_guidance import teacher_identities
    path = Path(checkpoint).expanduser().resolve(strict=True)
    if not path.is_relative_to(WORKSPACE / "logs"):
        raise ValueError("Mixed resume must use this workspace's logs")
    parent = json.loads((path.parent / "manifest.json").read_text())
    data = (path.parent / parent["config"]["effective_path"]).read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != parent["config"]["effective_sha256"]:
        raise ValueError("Parent frozen config hash mismatch")
    effective = json.loads(data)
    if parent["task_id"] != MIXED_TASK or effective["recovery_recipe"].get("recipe_version") != RECIPE_VERSION:
        raise ValueError("Resume is not from the confirmed dual-teacher mixed recipe")
    identities = teacher_identities(effective["agent"]["algorithm"]["bc_cfg"])
    loaded = torch.load(path, map_location="cpu", weights_only=False)
    metadata = loaded.get("joint_teachers", {})
    if metadata.get("teachers") != identities or not metadata.get("bc_optimizer"):
        raise ValueError("Mixed checkpoint lacks matching teachers and BC optimizer")
    for name in ("actor_state_dict", "critic_state_dict", "optimizer_state_dict"):
        if name not in loaded:
            raise ValueError(f"Mixed checkpoint lacks {name}")
    plan = {"mode": "mixed_full_resume", "checkpoint": str(path),
            "checkpoint_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "parent_run_id": parent["run_id"], "parent_task_id": MIXED_TASK,
            "checkpoint_iteration": loaded["iter"], "iteration_start": loaded["iter"],
            "iteration_semantics": "native RSL resume counter",
            "common_step_counter_start": loaded["infos"]["env_state"]["common_step_counter"],
            "teachers": identities, "initial_episode_length_randomization":
                effective["runtime"]["initial_episode_length_randomization"],
            "physics_and_rng": "fresh simulation episodes; not replayed",
            "parent_effective_config_sha256": digest}
    return loaded, plan, effective


def read_log_records(path, through_iteration):
    """Ignore later training data when an earlier checkpoint is selected."""
    rows, row = [], None
    with Path(path).open(errors="replace") as handle:
        for line in handle:
            match = re.search(r"Learning iteration (\d+)/",line)
            if match:
                if row is not None:
                    rows.append(row)
                iteration = int(match[1])
                if iteration > through_iteration:
                    row = None
                    break
                row = {"iteration":iteration}
            elif row is not None:
                match = re.search(re.escape(PREFIX)+r"([a-z_]+):\s*([-+\d.eE]+)",line)
                if match:
                    row[match[1]] = float(match[2])
                if "Iteration time:" in line:
                    row["complete"] = True
    if row is not None:
        rows.append(row)
    return [row for row in rows if row.get("complete") and "stage" in row]


def state_from_log(rows, iteration, step, steps_per_iteration, stages):
    matches = [row for row in rows if row["iteration"]==iteration]
    if not matches:
        raise ValueError(f"No complete curriculum log for checkpoint iteration {iteration}")
    row = matches[-1]
    # Stage never decreases. A fractional logged stage is the mean over a PPO
    # rollout containing a promotion; the stage at its end is the ceiling.
    stage = math.ceil(row["stage"]-1e-4)
    if not 0<=stage<len(stages):
        raise ValueError("Logged curriculum stage is invalid")
    timed_prefix = all(item.get("progression")=="iterations" for item in stages[:stage])
    if timed_prefix:
        start = sum(item["duration_iterations"] for item in stages[:stage])*steps_per_iteration
        exact = True
    else:
        transitions = [item for item in rows
                       if math.ceil(item["stage"]-1e-4)==stage]
        # Averaged logs locate a promotion within a rollout, not its exact step.
        # Use the end of that rollout: at most one iteration of extra waiting.
        start = (transitions[0]["iteration"]+1)*steps_per_iteration
        exact = False
    if not 0<=start<=step:
        raise ValueError("Stage timing inferred from logs exceeds checkpoint timing")
    return {"stage":stage,"stage_start":start,"stage_start_exact":exact,
            "logged_passed_windows":row.get("passed_windows"),
            "logged_teacher_ready":row.get("teacher_ready"),
            "log_iteration":iteration,"source":"stdout_log"}


def find_stdout_log(run_dir, explicit=None):
    if explicit is not None:
        path = Path(explicit).expanduser().resolve(strict=True)
        if not path.is_relative_to(WORKSPACE):
            raise ValueError("Resume log must belong to this workspace")
        return path
    for path in sorted((WORKSPACE/"run_logs").glob("*_web.json")):
        launch = json.loads(path.read_text())
        if launch.get("run_directory") and Path(launch["run_directory"]).resolve()==run_dir:
            return Path(launch["stdout_log"]).resolve(strict=True)
    raise ValueError("Cannot find launch stdout log; provide --resume-log")


def prepare_resume(checkpoint, *, quiet_tail_s=None, log_path=None):
    """Inspect trusted local artifacts without creating a simulator or run log."""
    import torch
    path = Path(checkpoint).expanduser().resolve(strict=True)
    if not path.is_relative_to(WORKSPACE/"logs"):
        raise ValueError("Teacher resume checkpoint must be in this workspace's logs")
    parent = json.loads((path.parent/"manifest.json").read_text())
    effective_path = path.parent/parent["config"]["effective_path"]
    config_bytes = effective_path.read_bytes()
    if hashlib.sha256(config_bytes).hexdigest()!=parent["config"]["effective_sha256"]:
        raise ValueError("Parent frozen config hash does not match its manifest")
    effective = json.loads(config_bytes)
    if parent["task_id"]!=TEACHER_TASK or effective["task_id"]!=TEACHER_TASK:
        raise ValueError("Stage resume is for the recovery teacher only")
    content = path.read_bytes()
    loaded = torch.load(path,map_location="cpu",weights_only=False)
    for key in ("actor_state_dict","critic_state_dict","optimizer_state_dict"):
        if not isinstance(loaded.get(key),dict):
            raise ValueError(f"Checkpoint is missing {key}")
    iteration = loaded["iter"]
    step = loaded["infos"]["env_state"]["common_step_counter"]
    if type(iteration) is not int or type(step) is not int or iteration<0 or step<0:
        raise ValueError("Checkpoint counters are invalid")
    params = effective["env"]["curriculum"]["recovery_teacher"]["params"]
    if "steps_per_iteration" not in params or any(
        item.get("progression")!="iterations" for item in params["stages"][:2]
    ):
        raise ValueError("Stage resume requires the current timed-early-stage teacher recipe")
    saved = loaded["infos"].get("recovery_teacher")
    source_tail = effective.get("recovery_recipe",{}).get("push_quiet_tail_s",0.)
    source_init = effective.get("initialization",{})
    # The original shared trainer starts with randomized episode lengths. Older
    # local resume records explicitly describe the full-length override, so keep
    # that behavior only when resuming one of those records, not the original run.
    random_initial_lengths = source_init.get(
        "initial_episode_length_randomization",
        source_init.get("simulation_episodes")!="fresh full-length episodes",
    )
    tail = 2. if quiet_tail_s is None else quiet_tail_s
    if tail not in (0.,1.5,2.):
        raise ValueError("Quiet tail must be 0, 1.5 or 2 seconds")
    if saved is not None:
        state = dict(saved)
        state.update(source="checkpoint",stage_start_exact=True)
        if saved.get("schema_version")!=1:
            raise ValueError("Unknown saved curriculum state version")
        if not (0<=saved["stage"]<len(params["stages"]) and
                0<=saved["stage_start"]<=step and saved["common_step_counter"]==step):
            raise ValueError("Saved curriculum state disagrees with checkpoint counters")
    else:
        log = find_stdout_log(path.parent,log_path)
        state = state_from_log(read_log_records(log,iteration),iteration,step,
                               params["steps_per_iteration"],params["stages"])
        state["log_path"] = str(log)
    # Legacy log values are rollout averages. Changed push timing also changes
    # the evaluation conditions. Neither is evidence for carrying a pass streak.
    carry_windows = saved is not None and tail==source_tail
    state["passed_windows"] = int(saved["passed_windows"]) if carry_windows else 0
    state["ready"] = bool(saved["ready"]) if carry_windows else False
    state["rates"] = saved["rates"] if carry_windows else [0.]*6
    state["samples"] = saved["samples"] if carry_windows else [0.]*6
    plan = {
        "mode":"ppo_stage_resume","parent_run_id":parent["run_id"],
        "parent_task_id":TEACHER_TASK,"checkpoint":str(path),
        "checkpoint_sha256":hashlib.sha256(content).hexdigest(),
        "checkpoint_iteration":iteration,"iteration_start":iteration+1,
        "common_step_counter_start":step,"curriculum_state":state,
        "actor_observation_normalization":"loaded with actor",
        "critic":"loaded","optimizer":"loaded","action_std_override":None,
        "simulation_episodes":("fresh states with randomized initial episode lengths"
                               if random_initial_lengths else "fresh full-length episodes"),
        "initial_episode_length_randomization":bool(random_initial_lengths),
        "partial_success_window":"restart with new completed episodes",
        "completed_window_streak":"preserved from checkpoint" if carry_windows else "restart",
        "window_restart_reason":None if carry_windows else
            "push timing changed" if tail!=source_tail else "legacy logs contain averaged state",
        "source_push_quiet_tail_s":source_tail,"push_quiet_tail_s":tail,
        "parent_effective_config_sha256":parent["config"]["effective_sha256"],
    }
    return loaded,plan,effective


def capture_curriculum(env):
    state = getattr(env,"_recovery_teacher_state",None)
    if state is None:
        return None
    return {"schema_version":1,"stage":state["stage"],
            "stage_start":state["stage_start"],
            "common_step_counter":env.common_step_counter,
            "passed_windows":state["passed_windows"],"ready":state["ready"],
            "rates":list(state["rates"]),"samples":list(state["samples"])}


def load_stage_resume(runner, checkpoint, plan, *, strict=True, map_location=None, native_load=None):
    """Use official checkpoint loading, then restore only our custom course state."""
    from mjlab_microduck.tasks import mdp
    if native_load is None:
        from mjlab.rl import MjlabOnPolicyRunner
        native_load = MjlabOnPolicyRunner.load
    infos = native_load(runner,str(checkpoint),strict=strict,
                        map_location=map_location or runner.device)
    env = runner.env.unwrapped
    if (env.common_step_counter!=plan["common_step_counter_start"] or
            runner.current_learning_iteration!=plan["checkpoint_iteration"]):
        raise ValueError("Official loaded counters disagree with the inspected checkpoint")
    # Adaptive PPO's LR is not a separate checkpoint field; optimizer groups
    # carry its last value, which must also update the algorithm's LR attribute.
    runner.alg.learning_rate = runner.alg.optimizer.param_groups[0]["lr"]
    runner.current_learning_iteration = plan["iteration_start"]
    state = mdp._recovery_teacher_state(env)
    restored = plan["curriculum_state"]
    mdp._recovery_teacher_advance(state,restored["stage"],restored["stage_start"])
    state.update(last_window=env.common_step_counter,profile_stage=None,
                 passed_windows=restored["passed_windows"],ready=restored["ready"],
                 rates=list(restored["rates"]),samples=list(restored["samples"]))
    state["labels"].fill_(-1)
    state["hold"].zero_();state["success"].zero_()
    env.episode_length_buf.zero_()
    # _reset_idx first applies the restored stage profile, then reset events
    # sample its starts, commands and DR. Empty old episodes do not enter counts.
    env.reset()
    return infos
