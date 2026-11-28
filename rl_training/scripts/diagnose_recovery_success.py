"""Bounded, read-only policy diagnostic; physics requires user authorization.

Run outputs must be under /tmp. The original metric is observed at its normal
call site, before automatic reset, without changing the metric or the policy.
No learning, rendering, TensorBoard or checkpoint writes occur.
"""

import argparse
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path

import torch
import mjlab.tasks
import mjlab_microduck.tasks
from mjlab.envs import ManagerBasedRlEnv
from mjlab.rl import MjlabOnPolicyRunner, RslRlVecEnvWrapper
from mjlab_microduck.tasks import mdp
from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import (
    RECOVERY_STAGES, SUCCESS_PARAMS, XgoduckRecoveryTeacherRlCfg,
    make_xgoduck_recovery_teacher_env_cfg,
)


class Observer:
    def __init__(self):
        self.active = False
        self.rows = []

    def __call__(self, env, **params):
        result = mdp.recovery_teacher_success_metric(env, **params)
        if self.active:
            data = env.scene["robot"].data
            state = mdp._recovery_teacher_state(env)
            z = data.root_link_pos_w[:,2]-env.scene.terrain.env_origins[:,2]
            q = data.root_link_quat_w
            cosine = 1.-2.*(q[:,1].square()+q[:,2].square())
            force = env.scene["feet_ground_contact"].data.force
            norms = torch.linalg.vector_norm(torch.nan_to_num(force),dim=-1)
            norms = norms.reshape(env.num_envs,-1)
            if norms.shape[1] != 2:
                raise RuntimeError(f"Expected two foot force slots, got {force.shape}")
            pose = ((z>=params["height"]) &
                    (cosine>=math.cos(math.radians(params["tilt_deg"]))) &
                    torch.isfinite(q).all(dim=1))
            # Columns: initial class, height, tilt, L/R force, pose, hold, success.
            self.rows.append(torch.stack((
                state["labels"].float(),z,
                torch.rad2deg(torch.acos(cosine.clamp(-1.,1.))),
                norms[:,0],norms[:,1],pose.float(),
                state["hold"],result,
            ),dim=-1).clone())
        return result


def summarize(trace, dones, dt):
    n = trace.shape[1]
    pose_hold = torch.zeros(n)
    pose_max = torch.zeros(n)
    strict_max = torch.zeros(n)
    frames = torch.zeros(n)
    pose_frames = torch.zeros(n)
    support_loss = torch.zeros(n)
    ever_strict = torch.zeros(n,dtype=torch.bool)
    records = []
    for row,done in zip(trace,dones):
        pose = row[:,5].bool()
        pose_hold = torch.where(pose,pose_hold+dt,0.)
        pose_max = torch.maximum(pose_max,pose_hold)
        strict_max = torch.maximum(strict_max,row[:,6])
        ever_strict |= row[:,7].bool()
        frames += 1
        pose_frames += pose.float()
        support_loss += (pose & ((row[:,3:5]<=SUCCESS_PARAMS["foot_force_min"]).any(dim=1))).float()
        for i in done.nonzero(as_tuple=False).flatten().tolist():
            records.append({
                "class":mdp._RECOVERY_TEACHER_CLASSES[int(row[i,0])],
                "end_strict":bool(row[i,7]),
                "ever_strict":bool(ever_strict[i]),
                "end_pose_1s":bool(pose_hold[i]>=SUCCESS_PARAMS["hold_s"]-1e-6),
                "ever_pose_1s":bool(pose_max[i]>=SUCCESS_PARAMS["hold_s"]-1e-6),
                "end_pose":bool(pose[i]),
                "pose_frame_fraction":float(pose_frames[i]/frames[i]),
                "support_loss_given_pose":float(support_loss[i]/pose_frames[i].clamp(min=1)),
                "max_pose_hold_s":float(pose_max[i]),
                "max_strict_hold_s":float(strict_max[i]),
                "end_height_m":float(row[i,1]),"end_tilt_deg":float(row[i,2]),
                "steps":int(frames[i]),
            })
            pose_hold[i] = pose_max[i] = strict_max[i] = 0.
            frames[i] = pose_frames[i] = support_loss[i] = 0.
            ever_strict[i] = False
    def aggregate(items):
        if not items:
            return {"episodes":0}
        keys = [k for k in items[0] if k not in ("class","steps")]
        return {"episodes":len(items),**{
            k:sum(float(item[k]) for item in items)/len(items) for k in keys}}
    return {"overall":aggregate(records),"classes":{
        name:aggregate([r for r in records if r["class"]==name])
        for name in mdp._RECOVERY_TEACHER_CLASSES},"episodes":records}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint",type=Path,required=True)
    parser.add_argument("--output-dir",type=Path,required=True)
    parser.add_argument("--device",default="cuda:0")
    parser.add_argument("--num-envs",type=int,default=64)
    parser.add_argument("--episodes",type=int,default=2)
    parser.add_argument("--stage",type=int,choices=range(5),default=1)
    parser.add_argument("--seed",type=int,default=42)
    args = parser.parse_args()
    output = args.output_dir.resolve()
    if not output.is_relative_to(Path("/tmp")):
        parser.error("Diagnostic outputs must be under /tmp")
    if not (1<=args.num_envs<=64 and 1<=args.episodes<=2):
        parser.error("Diagnostic is bounded to 64 environments and two episodes")
    checkpoint = args.checkpoint.resolve(strict=True)
    output.mkdir(parents=True,exist_ok=False)
    observer = Observer()
    cfg = make_xgoduck_recovery_teacher_env_cfg(play=False)
    cfg.scene.num_envs = args.num_envs
    cfg.seed = args.seed
    curriculum_params = dict(cfg.curriculum["recovery_teacher"].params)
    cfg.curriculum.clear()  # Freeze the chosen training stage for both modes.
    cfg.metrics["recovery_teacher_success"].func = observer
    raw = ManagerBasedRlEnv(cfg=cfg,device=args.device,render_mode=None)
    env = None
    try:
        state = mdp._recovery_teacher_state(raw)
        start = args.stage*2000*24
        mdp._recovery_teacher_advance(state,args.stage,start)
        raw.common_step_counter = start
        mdp.recovery_teacher_curriculum(raw,torch.empty(0,device=args.device,dtype=torch.long),
                                        **curriculum_params)
        agent_cfg = XgoduckRecoveryTeacherRlCfg
        env = RslRlVecEnvWrapper(raw,clip_actions=agent_cfg.clip_actions)
        runner = MjlabOnPolicyRunner(env,asdict(agent_cfg),log_dir=None,device=args.device)
        runner.load(str(checkpoint),load_cfg={"actor":True},map_location=args.device)
        policy = runner.get_inference_policy(device=args.device)
        report = {"checkpoint":str(checkpoint),
                  "checkpoint_sha256":hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
                  "stage":args.stage,"stage_profile":RECOVERY_STAGES[args.stage],
                  "num_envs":args.num_envs,"seed":args.seed,
                  "success_params":SUCCESS_PARAMS,"step_dt":raw.step_dt,"modes":{}}
        for mode in ("deterministic","stochastic"):
            observer.active = False
            raw.common_step_counter = start
            raw.reset(seed=args.seed)
            obs = env.get_observations()
            observer.rows = []
            observer.active = True
            dones = []
            with torch.inference_mode():
                for _ in range(raw.max_episode_length*args.episodes):
                    action = policy(obs,stochastic_output=mode=="stochastic")
                    obs,_,done,_ = env.step(action)
                    dones.append(done.bool().clone())
            observer.active = False
            trace = torch.stack(observer.rows).cpu()
            done = torch.stack(dones).cpu()
            torch.save({"columns":["class","height","tilt_deg","left_force",
                        "right_force","pose","hold","success"],
                        "trace":trace,"dones":done},output/f"{mode}_trace.pt")
            report["modes"][mode] = summarize(trace,done,raw.step_dt)
            print(mode,json.dumps(report["modes"][mode]["overall"]),flush=True)
        (output/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
        print(f"Report: {output/'report.json'}",flush=True)
    finally:
        (env if env is not None else raw).close()


if __name__ == "__main__":
    main()
