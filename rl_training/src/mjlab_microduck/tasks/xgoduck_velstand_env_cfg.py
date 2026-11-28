"""Confirmed XgoDuck dual-teacher walking/recovery recipe, 2026-10-13."""

import math
from copy import deepcopy
from dataclasses import asdict, dataclass, field, fields, replace
from pathlib import Path

from mjlab.envs.mdp import push_by_setting_velocity
from mjlab.managers import CurriculumTermCfg, EventTermCfg, MetricsTermCfg, RewardTermCfg
from mjlab.sensor import ContactMatch, ContactSensorCfg
from mjlab_microduck.robot.xgoduck_constants import XGODUCK_STANDUP_ROBOT_CFG, XGODUCK_STAND_Z
from . import mdp
from .microduck_velstand_env_cfg import make_microduck_velstand_env_cfg
from .xgoduck_velocity_env_cfg import XgoduckRlCfg, make_xgoduck_velocity_env_cfg, apply_xgoduck_velocity_profile
from .teacher_guidance import PpoWithTeachersCfg
from mjlab.rl import RslRlOnPolicyRunnerCfg
from mjlab_microduck.mixed_evaluation import EVALUATION_CONFIG

REFERENCE_COMMIT = "94328f5b43c8ac825c90f0e564e7d1b926cd770d"
STEPS_PER_ITERATION = 24
HEIGHT_SCALE = XGODUCK_STAND_Z / 0.117  # Initial geometry estimate; not measured gait height.
RECOVERED_Z = 0.09 * HEIGHT_SCALE
RECIPE_VERSION = "2026-10-13-dual-teachers-timed-course"
WORKSPACE = Path(__file__).resolve().parents[3]
WALK_RUN = WORKSPACE / "logs/rsl_rl/xgoduck_velocity/2026-10-10_11-19-40_czq_xgoduck_luwu_4096env_10000iter_gpu1"
WALK_TEACHER = WALK_RUN / "model_9999.pt"
STUDENT_INITIAL = WALK_RUN / "model_3000.pt"
RECOVERY_TEACHER = WORKSPACE / "logs/rsl_rl/xgoduck_recovery_teacher/2026-10-12_11-21-33_czq_xgoduck_recovery_teacher_stage2_resume8000_quiet2s_randomstart_4096env_12000iter_gpu1/model_20000.pt"
RESET_CATALOG = Path(__file__).resolve().parents[1] / "robot/xgoduck/recovery_reset_catalog.json"
RECOVERY_CRITERIA = {"up_z": RECOVERED_Z, "up_tilt_deg": 25., "hold_s": .5,
                     "fallen_tilt_deg": 40., "min_fallen_s": .5}
COURSE = [(0, 0., 0.), (150, 0., .20), (700, .15, .20),
          (1000, .30, .20), (1400, .45, .20)]
SAMPLING_STAGES = [
    {"back_min_deg": 15, "probabilities": [1.-prone-crouch, crouch,
        prone*6/13, prone*5/26, prone*5/26, prone*2/13]}
    for _, prone, crouch in COURSE
]
BC_CONFIG = {"checkpoint_path": str(RECOVERY_TEACHER), "anchor_checkpoint_path": str(WALK_TEACHER),
             "recovery_sha256": "25cbd0f427b3b4c3a83473e3c23fba79567f2809926ce7c152c645e97fba8dfa",
             "walk_sha256": "4916a97fb518ec770957ab49c9d54bba8aca07b3bd9b3a4dbe262623e0aef1f8",
             "coef": 1., "anchor_coef": 1., "learning_rate": 3e-4,
             "gate_tilt_deg": 35., "anchor_tilt_deg": 25., "epochs": 5,
             "mini_batches": 4, "min_mini_batch": 512, "min_samples": 64,
             "gravity_slice": (3, 6), "twist_slice": (48, 51)}

@dataclass
class JointRunnerCfg(RslRlOnPolicyRunnerCfg):
    evaluation_cfg: dict = field(default_factory=lambda: deepcopy(EVALUATION_CONFIG))


XgoduckVelStandRlCfg = replace(
    JointRunnerCfg(**{item.name: getattr(XgoduckRlCfg, item.name) for item in fields(XgoduckRlCfg)}),
    experiment_name="xgoduck_velstand", run_name="xgoduck_walk_recovery",
    max_iterations=20_000,
    algorithm=PpoWithTeachersCfg(**{k: v for k, v in asdict(XgoduckRlCfg.algorithm).items()
                                    if k != "class_name"}, bc_cfg=deepcopy(BC_CONFIG)),
)


def observation_slices(cfg):
    """Locate named terms, then verify the confirmed 61D teacher contract."""
    widths = {"base_ang_vel": 3, "projected_gravity": 3, "joint_pos": 14,
              "joint_vel": 14, "actions": 14, "command": 3,
              "head_command": 4, "body_command": 6}
    result, offset = {}, 0
    for name in cfg.observations["actor"].terms:
        result[name] = (offset, offset + widths[name])
        offset += widths[name]
    if offset != 61 or result["projected_gravity"] != (3, 6) or result["command"] != (48, 51):
        raise ValueError("Actor observation ordering differs from the confirmed teacher contract")
    return result


TRACKING_REFINEMENT = {
    "relative_linear_velocity": {"axis": "xy", "weight": -.3},
    "relative_angular_velocity": {"axis": "yaw", "weight": -.5},
}


def apply_tracking_refinement(cfg):
    """Only add the two declared tracking costs to an existing frozen recipe."""
    for name, values in TRACKING_REFINEMENT.items():
        if name in cfg.rewards:
            raise ValueError(f"Tracking refinement already exists: {name}")
        cfg.rewards[name] = RewardTermCfg(
            func=mdp.standing_relative_velocity_penalty, weight=values["weight"],
            params={**deepcopy(RECOVERY_CRITERIA), "command_name": "twist",
                    "axis": values["axis"], "min_command": .05, "ramp_s": .5})


def make_xgoduck_velstand_env_cfg(play=False):
    cfg = make_microduck_velstand_env_cfg(play=play,rough=False)
    cfg.scene.entities = {"robot": XGODUCK_STANDUP_ROBOT_CFG}
    apply_xgoduck_velocity_profile(cfg)
    cfg.sim.nconmax = max(cfg.sim.nconmax or 0,200)
    observation_slices(cfg)

    # Pin the already-learned walk's curricula, keeping recovery curricula relative
    # to this new run. Do not set a global warm-start flag affecting other tasks.
    walk_keys = make_xgoduck_velocity_env_cfg(play=play).curriculum.keys()
    for name in walk_keys:
        term = cfg.curriculum[name]
        for key,stages in list(term.params.items()):
            if isinstance(stages,list) and stages and all(isinstance(v,dict) and "step" in v for v in stages):
                last = deepcopy(stages[-1]);last["step"] = 0
                term.params[key] = [last]
                if key == "weight_stages":
                    cfg.rewards[term.params["reward_name"]].weight = last["weight"]

    cfg.rewards["height_progress"].params["ceiling"] = XGODUCK_STAND_Z-0.002
    cfg.rewards["com_upward_velocity"].params["max_height"] = XGODUCK_STAND_Z+0.01
    cfg.rewards["head_pose_bias"].params.update(
        gate_height_low=RECOVERED_Z,gate_height_high=0.11*HEIGHT_SCALE,
    )
    cfg.rewards["fallen_tax"].func = mdp.joint_fallen_tax
    cfg.rewards["fallen_tax"].params = deepcopy(RECOVERY_CRITERIA)
    cfg.rewards["recovery_success"].func = mdp.joint_recovery_bounty
    cfg.rewards["recovery_success"].params = deepcopy(RECOVERY_CRITERIA)
    # Keep the reference's continuously-fallen timer. The independent
    # assessment's 8s observation budget is not a training attempt deadline.
    cfg.terminations["fallen_too_long"].params["gate_z_below"] = 0.08*HEIGHT_SCALE
    for name, func in (("online_recovery_attempts", mdp.joint_recovery_attempts),
                       ("online_recovery_completions", mdp.joint_recovery_completions)):
        cfg.metrics[name] = MetricsTermCfg(func=func, params=deepcopy(RECOVERY_CRITERIA), reduce="last")

    for name,fn in [("action_rate_l2",mdp.action_rate_l2_fallen_scaled),("joint_torque_rate_l2",mdp.joint_torque_rate_l2_fallen_scaled)]:
        cfg.rewards[name] = RewardTermCfg(func=fn,weight=cfg.rewards[name].weight,
            params={"fallen_scale":0.1,"gate_tilt_above_deg":40.0})

    # The model has whole-link collision meshes, not separately labelled servo
    # housings. Limb impact is a proxy; never call it measured servo impact.
    sensor_specs = [
        ("limb_ground_contact","geom",r"^(left|right)_(hip_yaw|hip_roll|thigh|shin)_collision$"),
        ("head_ground_contact","body",r"^(neck|neck_pitch|yaw_roll_motion|jaw_soft)$"),
        ("trunk_ground_contact","body",r"^trunk_base$"),
    ]
    sensors = [ContactSensorCfg(name=name,
        primary=ContactMatch(mode=mode,pattern=pattern,entity="robot"),
        secondary=ContactMatch(mode="body",pattern="terrain"),fields=("force",),
        reduce="netforce",num_slots=1) for name,mode,pattern in sensor_specs]
    cfg.scene.sensors = tuple(cfg.scene.sensors)+tuple(sensors)
    protection = [("limb_impact",mdp.body_impact_cost,-.02,{"sensor_name":"limb_ground_contact","threshold":2.0}),
        ("head_impact",mdp.body_impact_cost,-.01,{"sensor_name":"head_ground_contact","threshold":15.0}),
        ("trunk_impact",mdp.body_impact_cost,-.01,{"sensor_name":"trunk_ground_contact","threshold":20.0}),
        ("servo_acc_spike",mdp.servo_acc_spike_penalty,-.001,{"acc_thresh":300.0}),
        ("servo_stall",mdp.servo_stall_penalty,-.05,{"torque_thresh":.4,"vel_thresh":.5}),
        ("gentle_rise",mdp.trunk_vertical_accel_penalty,.005,{})]
    for name,fn,full,params in protection:
        cfg.rewards[name] = RewardTermCfg(func=fn,weight=full*.25,params=params)
        if not play:
            cfg.curriculum[name+"_weight"] = CurriculumTermCfg(func=mdp.reward_weight,
                params={"reward_name":name,"weight_stages":[{"step":0,"weight":full*.25},
                    {"step":1000*STEPS_PER_ITERATION,"weight":full}]})

    cfg.events["random_prone_init"].func = mdp.joint_catalog_reset
    cfg.events["random_prone_init"].params = {
        "catalog_path": str(RESET_CATALOG), "stages": deepcopy(SAMPLING_STAGES),
        "stage_index": len(COURSE)-1 if play else 0,
    }
    if not play:
        cfg.curriculum["prone_init_prob"].params["param_stages"] = [
            {"step":iteration*STEPS_PER_ITERATION,"params":{"stage_index":index}}
            for index,(iteration,_,_) in enumerate(COURSE)]
        cfg.curriculum["fell_over_disable"].params["param_stages"] = [
            {"step":0,"params":{"limit_angle":math.radians(70)}},
            {"step":100*STEPS_PER_ITERATION,"params":{"limit_angle":math.pi}}]
    for name,full in [("fallen_tax",-.5),("recovery_success",10.),("com_upward_velocity",2.)]:
        key = {"fallen_tax":"fallen_tax_weight","recovery_success":"recovery_success_weight","com_upward_velocity":"com_upward_weight"}[name]
        cfg.curriculum[key].params["weight_stages"] = [
            {"step":0,"weight":0.},{"step":600*STEPS_PER_ITERATION,"weight":full}]
    cfg.events.pop("push_robot", None)
    for name, term in list(cfg.curriculum.items()):
        if term.params.get("event_name") == "push_robot":
            del cfg.curriculum[name]
    cfg.curriculum.pop("topple_push_range", None)
    cfg.events["topple_push"] = EventTermCfg(func=push_by_setting_velocity,mode="interval",
        interval_range_s=(4.,8.),params={"velocity_range":{"x":(-.14,.14),"y":(-.14,.14)}})
    if play:
        # Playback starts upright but keeps all recovery mechanics active.
        cfg.curriculum.clear()
        for name,_,full,_ in protection:cfg.rewards[name].weight = full
        for name,full in [("fallen_tax",-.5),("recovery_success",10.),("com_upward_velocity",2.)]:cfg.rewards[name].weight = full
    return cfg
