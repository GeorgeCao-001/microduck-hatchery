"""Independent walking assessments with fixed command distributions and saved actors."""
import argparse
from dataclasses import asdict
from copy import deepcopy
import hashlib
import json
import math
import os
from pathlib import Path
import time
import torch
import mjlab.tasks

from mjlab_microduck.mixed_evaluation import policy_from_state, preserve_rng, wilson
from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import CATEGORIES, EVALUATION, TASK_ID


def filtered_motion_values(window):
    """Compare signed net motion first; take norms/errors only after averaging."""
    actual,target=window.last_motion_actual,window.last_motion_target
    moving,turning,pure=(window.last_values[:,i] for i in (1,9,7))
    target_speed=target[:,:2].norm(dim=1)
    error_xy=(actual[:,:2]-target[:,:2]).norm(dim=1)
    error_yaw=(actual[:,2]-target[:,2]).abs()
    unit=target[:,:2]/target_speed.clamp_min(1e-6)[:,None]
    along=(actual[:,:2]*unit).sum(dim=1)
    cross=(actual[:,:2]-along[:,None]*unit).norm(dim=1)
    return torch.stack((window.last_values[:,0],moving,turning,error_xy,
        error_xy/target_speed.clamp_min(1e-6)*moving,error_yaw,
        error_yaw/target[:,2].abs().clamp_min(1e-6)*turning,
        target_speed,actual[:,:2].norm(dim=1),along*moving,cross*moving,
        target[:,2].abs()*turning,actual[:,2]*target[:,2].sign()*turning,
        pure,window.last_initial_heading_error,actual[:,2].abs()*pure),dim=1)


def filtered_motion_summary(values):
    def mean(index,count):
        return values[index]/values[count] if values[count]>0 else None
    return dict(windows=int(values[0]),translation_windows=int(values[1]),turning_windows=int(values[2]),
        mae_xy=mean(3,0),mape_xy=mean(4,1),mae_yaw=mean(5,0),mape_yaw=mean(6,2),
        target_speed_m_s=mean(7,0),actual_speed_m_s=mean(8,0),
        along_speed_m_s=mean(9,1),cross_speed_abs_m_s=mean(10,1),
        target_yaw_abs_rad_s=mean(11,2),actual_yaw_along_command_rad_s=mean(12,2),
        pure_translation_windows=int(values[13]),initial_heading_error_rad=mean(14,13),
        uncommanded_yaw_abs_rad_s=mean(15,13))


def publish_report(report,writer,iteration):
    summaries={**report['classes'],'overall':report['overall']}
    for band,classes in report.get('speed_bands',{}).items():
        summaries.update({name+'_'+band:values for name,values in classes.items()})
    for name,values in summaries.items():
        for key,value in values.items():
            if type(value) in (int,float) and math.isfinite(value):
                writer.add_scalar(f'Metrics/independent_velocity/{name}/{key}',value,iteration)
    writer.add_scalar('Metrics/independent_velocity/evaluation_failed',0,iteration)
    writer.flush()


def evaluate(env_cfg,actor_cfg,state,device,settings,clip_actions=None,initial_step=0):
    from mjlab.envs import ManagerBasedRlEnv
    from mjlab.managers import MetricsTermCfg
    from mjlab.rl import RslRlVecEnvWrapper
    from mjlab_microduck.tasks.mdp import WalkingVelocityCommandCfg, window_metric_summary
    records=[]
    started=time.monotonic()
    # Construction, all resets and steps share inference mode, including delays.
    with preserve_rng(device),torch.inference_mode():
        for seed in settings['seeds']:
            cfg=deepcopy(env_cfg)
            cfg.scene.num_envs=settings['num_envs']
            cfg.seed=seed
            # Stratified commands belong only to the independent assessment.
            # Ordinary PPO training continues to use its original sampler.
            if not isinstance(cfg.commands['twist'],WalkingVelocityCommandCfg):
                cfg.commands['twist']=WalkingVelocityCommandCfg(**vars(cfg.commands['twist']))
            cfg.commands['twist'].heading_command=False
            cfg.commands['twist'].ranges.heading=None
            cfg.commands['twist'].rel_heading_envs=0.
            cfg.commands['twist'].rel_world_envs=0.
            cfg.commands['twist'].rel_forward_envs=0.
            cfg.commands['twist'].resampling_time_range=(1e9,1e9)
            cfg.events.pop('push_robot',None)
            if 'walking_tracking' in cfg.curriculum:
                cfg.curriculum['walking_tracking'].params['evaluation_mode']=True
            capture={}
            def observe(env):
                data=env.scene['robot'].data
                capture['target']=env.command_manager.get_command('twist').clone()
                capture['actual']=torch.cat((data.root_link_lin_vel_b[:,:2],data.root_link_ang_vel_b[:,2:3]),dim=1).clone()
                return torch.zeros(env.num_envs,device=env.device)
            cfg.metrics['walking_assessment_capture']=MetricsTermCfg(func=observe,reduce='last')
            raw=ManagerBasedRlEnv(cfg=cfg,device=device,render_mode=None)
            env=RslRlVecEnvWrapper(raw,clip_actions=clip_actions)
            raw.common_step_counter=initial_step
            try:
                policy=policy_from_state(env.get_observations(),actor_cfg,state,device)
                term=raw.command_manager.get_term('twist')
                term.limits.update({k:settings[k] for k in ('forward_max','backward_max','lateral_max','yaw_max')})
                for index,name in enumerate(CATEGORIES):
                    term.evaluation_category=index
                    raw.reset(seed=seed)
                    obs=env.get_observations()
                    n=raw.num_envs
                    speed_bands=term.speed_band.cpu().tolist()
                    failed=torch.zeros(n,device=device,dtype=torch.bool)
                    # sums: MAE xy, MAPE xy, MAE yaw, MAPE yaw, target/actual speed/yaw.
                    sums=torch.zeros((2,n,8),device=device,dtype=torch.float64)
                    counts=torch.zeros((2,n,3),device=device,dtype=torch.long)
                    window=getattr(raw,'_window_displacement_term',None)
                    window_sums=torch.zeros((2,n,12),device=device,dtype=torch.float64) if window is not None else None
                    filtered_sums=torch.zeros((2,n,16),device=device,dtype=torch.float64) if window is not None else None
                    for step in range(1,math.ceil(settings['episode_s']/raw.step_dt)+1):
                        action=policy(obs,stochastic_output=False)
                        failed |= ~torch.isfinite(action).all(dim=1)
                        obs,_,done,_=env.step(torch.nan_to_num(action))
                        target,actual=capture['target'],capture['actual']
                        valid=~failed & torch.isfinite(actual).all(dim=1) & torch.isfinite(target).all(dim=1)
                        xy=(actual[:,:2]-target[:,:2]).norm(dim=1)
                        yaw=(actual[:,2]-target[:,2]).abs()
                        speed=target[:,:2].norm(dim=1)
                        turn=target[:,2].abs()
                        moving=valid&(speed>=.05)
                        turning=valid&(turn>=.05)
                        values=torch.stack((xy,torch.where(moving,xy/speed.clamp_min(.05),0.),
                            yaw,torch.where(turning,yaw/turn.clamp_min(.05),0.),speed,actual[:,:2].norm(dim=1),
                            turn,actual[:,2].abs()),dim=1)
                        for part in (0,1):
                            if part==1 and step*raw.step_dt<=settings['transient_s']:
                                continue
                            sums[part].add_(torch.where(valid[:,None],values,0.))
                            counts[part,:,0].add_(valid.long())
                            counts[part,:,1].add_(moving.long())
                            counts[part,:,2].add_(turning.long())
                        if window is not None:
                            completed=window.completed&~failed
                            window_values=torch.where(completed[:,None],window.last_values,0.)
                            filtered_values=torch.where(completed[:,None],filtered_motion_values(window),0.)
                            window_sums[0].add_(window_values)
                            filtered_sums[0].add_(filtered_values)
                            # A steady window must start after the transient,
                            # rather than only ending after it.
                            if step*raw.step_dt-window.duration>=settings['transient_s']-1e-8:
                                window_sums[1].add_(window_values)
                                filtered_sums[1].add_(filtered_values)
                        failed |= done.bool()
                    sums_cpu,counts_cpu=sums.cpu().tolist(),counts.cpu().tolist()
                    window_cpu=window_sums.cpu().tolist() if window is not None else None
                    filtered_cpu=filtered_sums.cpu().tolist() if window is not None else None
                    failures=failed.cpu().tolist()
                    for lane in range(n):
                        row=dict(category=name,seed=seed,speed_band=speed_bands[lane],no_termination=not failures[lane])
                        for part,prefix in ((0,'full_'),(1,'steady_')):
                            total,moving,turning=counts_cpu[part][lane]
                            for k,label in enumerate(('mae_xy','mape_xy','mae_yaw','mape_yaw','target_speed_m_s','actual_speed_m_s','target_yaw_abs_rad_s','actual_yaw_abs_rad_s')):
                                denominator=moving if k==1 else turning if k==3 else total
                                row[prefix+label]=sums_cpu[part][lane][k]/denominator if denominator else None
                            row[prefix+'frames']=total
                            row[prefix+'xy_relative_samples']=moving
                            row[prefix+'yaw_relative_samples']=turning
                            if window_cpu is not None:
                                row.update({prefix+'window_'+key:value for key,value in
                                            window_metric_summary(window_cpu[part][lane]).items()})
                                row.update({prefix+'filtered_'+key:value for key,value in
                                            filtered_motion_summary(filtered_cpu[part][lane]).items()})
                        records.append(row)
                    print(f'[assessment] seed={seed}, category={name}: {n} trials complete',flush=True)
            finally:
                env.close()
    classes={}
    for name in CATEGORIES:
        rows=[r for r in records if r['category']==name]
        good=sum(r['no_termination'] for r in rows)
        low,high=wilson(good,len(rows))
        values=dict(attempts=len(rows),successes=good,success_rate=good/len(rows),
                    no_termination_rate=good/len(rows),ci95_low=low,ci95_high=high)
        for key in rows[0]:
            if key.startswith(('full_','steady_')):
                items=[r[key] for r in rows if r[key] is not None]
                values[key]=sum(items)/len(items) if items else None
        classes[name]=values
    bands={}
    for band_index,band_name in enumerate(('low','medium','high')):
        bands[band_name]={}
        for name in CATEGORIES:
            rows=[r for r in records if r['category']==name and r['speed_band']==band_index]
            if not rows:
                continue
            good=sum(r['no_termination'] for r in rows)
            values=dict(attempts=len(rows),successes=good,no_termination_rate=good/len(rows))
            for key in rows[0]:
                if key.startswith(('full_','steady_')):
                    items=[r[key] for r in rows if r[key] is not None]
                    values[key]=sum(items)/len(items) if items else None
            bands[band_name][name]=values
    good=sum(r['no_termination'] for r in records)
    low,high=wilson(good,len(records))
    return dict(kind='walking',classes=classes,speed_bands=bands,records=records,
        overall=dict(attempts=len(records),successes=good,success_rate=good/len(records),
                     no_termination_rate=good/len(records),ci95_low=low,ci95_high=high),
        settings=settings,criteria=dict(minimum_relative_target=.05,
            motion_filter_window_s=env_cfg.rewards['window_displacement_tracking'].params.get('window_s',1.)
                if 'window_displacement_tracking' in env_cfg.rewards else None),
        motion_filter=dict(enabled='window_displacement_tracking' in env_cfg.rewards,
            method='signed net motion over complete non-overlapping reward windows',
            pure_translation_reference='held initial heading through continuous pure translation',
            turning_reference='commanded net rotation and arc displacement within each window',
            invalid_or_partial_windows='excluded',raw_metrics='preserved',
            groups=dict(pure_translation=['forward','backward','lateral'],
                turn_in_place=['turn_in_place'],translation_and_turn=['forward_turn','backward_turn','combined'])),
        duration_s=time.monotonic()-started,action_mode='deterministic',extra_pushes=False,
        observation_noise=env_cfg.observations['actor'].enable_corruption)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--checkpoint',type=Path,required=True)
    parser.add_argument('--run-directory',type=Path,required=True)
    parser.add_argument('--device',default='cuda:0')
    parser.add_argument('--output-directory',type=Path,
                        help='separate report directory inside this run; existing reports are never replaced')
    args=parser.parse_args()
    import mjlab.tasks
    from mjlab.tasks.registry import load_env_cfg,load_rl_cfg
    from mjlab_microduck.frozen_config import restore_frozen,_ordered,parent_mapping_orders
    run=args.run_directory.resolve(strict=True)
    checkpoint=args.checkpoint.resolve(strict=True)
    workspace=Path(__file__).resolve().parents[2]
    if not run.is_relative_to(workspace/'logs/rsl_rl') or checkpoint.parent!=run:
        parser.error('Evaluation must belong to its workspace run')
    manifest=json.loads((run/'manifest.json').read_text())
    raw=(run/manifest['config']['effective_path']).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=manifest['config']['effective_sha256'] or manifest['task_id']!=TASK_ID:
        parser.error('Walking evaluation config identity mismatch')
    frozen=json.loads(raw)
    orders=parent_mapping_orders(frozen,run)
    template=load_env_cfg(TASK_ID)
    # Preserve the typed command schema of historical experiment snapshots.
    if 'category_probabilities' in frozen['env']['commands']['twist']:
        from mjlab_microduck.tasks.mdp import WalkingVelocityCommandCfg
        template.commands['twist']=WalkingVelocityCommandCfg(**vars(template.commands['twist']))
    cfg=restore_frozen(template,_ordered(frozen['env'],orders,'/env'))
    agent=restore_frozen(load_rl_cfg(TASK_ID),_ordered(frozen['agent'],orders,'/agent'))
    state=torch.load(checkpoint,map_location='cpu',weights_only=False)
    step=state['iter']
    directory=args.output_directory.resolve() if args.output_directory is not None else run/'evaluations'
    if not directory.is_relative_to(run) or directory==run:
        parser.error('Reports must be in a subdirectory of their workspace run')
    output=directory/f'model_{step}.json'
    if args.output_directory is not None and output.exists():
        parser.error('Report already exists; choose a new output directory')
    status=output.with_suffix('.status.json')
    def mark(value,**extra):
        status.parent.mkdir(parents=True,exist_ok=True)
        temp=status.with_suffix('.json.pending')
        temp.write_text(json.dumps(dict(state=value,pid=os.getpid(),checkpoint=str(checkpoint),**extra)))
        temp.replace(status)
    mark('running')
    try:
        report=evaluate(cfg,asdict(agent.actor),state['actor_state_dict'],args.device,agent.evaluation_cfg,agent.clip_actions,
                        initial_step=step*agent.num_steps_per_env)
        report.update(iteration=step,checkpoint=str(checkpoint),checkpoint_sha256=hashlib.sha256(checkpoint.read_bytes()).hexdigest(),
            source_run_id=manifest['run_id'],effective_config_sha256=manifest['config']['effective_sha256'],
            evaluation_revision_sha256={name:hashlib.sha256((Path(__file__).parent/name).read_bytes()).hexdigest()
                for name in ('walking_evaluation.py','tasks/mdp.py')})
        temp=output.with_suffix('.json.pending')
        temp.write_text(json.dumps(report,allow_nan=False))
        temp.replace(output)
        mark('completed',report=str(output))
        print(json.dumps(report['classes']),flush=True)
    except BaseException as error:
        mark('failed',error=str(error))
        raise


if __name__=='__main__':
    main()
