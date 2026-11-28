"""Read-only per-rollout telemetry, reusing the Web velocity accumulator."""
from pathlib import Path
import sys
import torch

UI_ROOT = Path('/home/renatus/rl-training-ui')
if str(UI_ROOT) not in sys.path:
    sys.path.insert(0,str(UI_ROOT))
from workers.velocity_metrics import VelocityAccumulator
from mjlab_microduck.tasks.xgoduck_walking_teacher_env_cfg import CATEGORIES

COMMAND_ZERO_TOLERANCE = 1e-6


class WalkingTelemetry:
    def __init__(self,env):
        self.env = env
        self.global_metrics = VelocityAccumulator(include_planar=True)
        self.accumulators = [VelocityAccumulator(include_planar=True) for _ in CATEGORIES]
        self.moments = torch.zeros((len(CATEGORIES),5),device=env.device,dtype=torch.float64)
        self.last_step = -1
        term = env.command_manager.get_term('twist')
        original = term._update_metrics
        def update():
            result = original()
            if env.common_step_counter<=0 or self.last_step==env.common_step_counter or not hasattr(env,'reset_buf'):
                return result
            self.last_step = env.common_step_counter
            data = term.robot.data
            actual = torch.cat((data.root_link_lin_vel_b[:,:2],data.root_link_ang_vel_b[:,2:3]),dim=-1)
            target = term.command
            active = ~env.reset_buf
            self.global_metrics.add(target,actual,active)
            category,_ = self.labels(term)
            for index,acc in enumerate(self.accumulators):
                mask = active & (category==index)
                acc.add(target,actual,mask)
                values = torch.stack((target[:,:2].norm(dim=1),actual[:,:2].norm(dim=1),
                                      target[:,2].abs(),actual[:,2].abs(),torch.ones_like(target[:,0])),dim=1)
                finite = torch.isfinite(values).all(dim=1)&mask
                self.moments[index].add_(torch.where(finite[:,None],values,0.).sum(dim=0))
            return result
        term._update_metrics = update

    def labels(self,term):
        if hasattr(term,'category'):
            return term.category,term.speed_band
        # Passive labels for the ordinary sampler; never alter its commands.
        vx,vy,yaw = term.command.unbind(dim=1)
        # Classify the command itself. The separate .05 MAPE threshold must not
        # turn small nonzero translation/turn commands into a zero-target class.
        x,y,w = (value.abs()>COMMAND_ZERO_TOLERANCE for value in (vx,vy,yaw))
        category = torch.full_like(vx,7,dtype=torch.long)
        category[~x&~y&~w]=0
        category[x&~y&~w&(vx>0)]=1
        category[x&~y&~w&(vx<0)]=2
        category[~x&y&~w]=3
        category[~x&~y&w]=4
        category[x&~y&w&(vx>0)]=5
        category[x&~y&w&(vx<0)]=6
        ranges=term.cfg.ranges
        limits=torch.tensor([max(abs(v) for v in ranges.lin_vel_x),
                             max(abs(v) for v in ranges.lin_vel_y),
                             max(abs(v) for v in ranges.ang_vel_z)],device=self.env.device).clamp_min(.05)
        fraction=(term.command.abs()/limits).amax(dim=1)
        band=(fraction*3).long().clamp(0,2)
        return category,band

    def write(self,writer,iteration):
        for key,value in self.global_metrics.log_values().items():
            writer.add_scalar('Metrics/twist/'+key,value,iteration)
        self.global_metrics = VelocityAccumulator(include_planar=True)
        means = self.moments.cpu().tolist()
        term = self.env.command_manager.get_term('twist')
        category,band = self.labels(term)
        if not hasattr(term,'category'):
            writer.add_scalar('Metrics/command_classification/version',2,iteration)
            writer.add_scalar('Metrics/command_classification/zero_tolerance',COMMAND_ZERO_TOLERANCE,iteration)
        counts = torch.bincount(category,minlength=len(CATEGORIES)).cpu().tolist()
        bands = torch.bincount(band,minlength=3).cpu().tolist()
        for i,name in enumerate(CATEGORIES):
            for key,value in self.accumulators[i].log_values().items():
                writer.add_scalar(f'Metrics/command_tracking/{name}/{key}',value,iteration)
            total = means[i][4]
            writer.add_scalar(f'Metrics/command_tracking/{name}/control_step_samples',int(total),iteration)
            if total:
                for key,value in zip(('target_speed_m_s','actual_speed_m_s','target_yaw_abs_rad_s','actual_yaw_abs_rad_s'),means[i][:4]):
                    writer.add_scalar(f'Metrics/command_tracking/{name}/{key}',value/total,iteration)
            writer.add_scalar(f'Metrics/command_envs/{name}',counts[i],iteration)
        for i,name in enumerate(('low','medium','high')):
            writer.add_scalar(f'Metrics/speed_band_envs/{name}',bands[i],iteration)
        window=getattr(self.env,'_window_displacement_term',None)
        if window is not None:
            values=window.drain_statistics()
            for key,value in values.items():
                if value is not None:
                    writer.add_scalar('Metrics/window_displacement/'+key,value,iteration)
            reward_cfg=self.env.reward_manager.get_term_cfg('window_displacement_tracking')
            base_weight=reward_cfg.weight
            translation_weight=base_weight*reward_cfg.params.get('pure_translation_scale',1.)
            writer.add_scalar('Metrics/window_displacement/base_weight',base_weight,iteration)
            writer.add_scalar('Metrics/window_displacement/pure_translation_weight',translation_weight,iteration)
            if 'initial_heading_drift' in self.env.cfg.rewards:
                heading_weight=self.env.reward_manager.get_term_cfg('initial_heading_drift').weight
                writer.add_scalar('Metrics/window_displacement/initial_heading_penalty_weight',heading_weight,iteration)
            if values['completed_windows'] and not getattr(self,'_window_announced',False):
                print(f"[window] Completed {values['completed_windows']} independent {window.duration:g}s windows; "
                      f"max additional reward {translation_weight:g}/s for pure translation, {base_weight:g}/s otherwise",flush=True)
                self._window_announced=True
        corridor=getattr(self.env,'_translation_corridor_term',None)
        if corridor is not None:
            values=corridor.drain_statistics()
            for key,value in values.items():
                if value is not None:
                    writer.add_scalar('Metrics/translation_corridor/'+key,value,iteration)
            cfg=self.env.reward_manager.get_term_cfg('pure_translation_corridor')
            writer.add_scalar('Metrics/translation_corridor/weight',cfg.weight,iteration)
            if values['mean_cost'] is not None:
                writer.add_scalar('Metrics/translation_corridor/mean_penalty_per_s',
                    cfg.weight*values['mean_cost'],iteration)
        self.accumulators = [VelocityAccumulator(include_planar=True) for _ in CATEGORIES]
        self.moments.zero_()
