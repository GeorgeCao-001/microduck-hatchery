"""Native PPO runner with existing background-assessment plumbing and telemetry."""
from copy import deepcopy
from pathlib import Path
import os
import subprocess
import time
from mjlab_microduck.tasks import JointOnPolicyRunner, MicroduckOnPolicyRunner


class WalkingTeacherRunner(JointOnPolicyRunner):
    ASSESSMENT_MODULE = 'mjlab_microduck.walking_evaluation'
    ASSESSMENT_NAMESPACE = 'Metrics/independent_velocity'

    def __init__(self,env,train_cfg,log_dir=None,device='cpu',**kwargs):
        self._assessment_cfg=deepcopy(train_cfg['evaluation_cfg'])
        self._last_assessment=-1
        self._assessment_queue=[]
        self._assessment_process=self._assessment_checkpoint=None
        self._baseline_saved=False
        self._baseline_iteration=None
        self._saving_baseline=False
        self._final_iteration=None
        self._initial_iteration=0
        self._assessment_completed_offset=int(os.environ.get('MICRODUCK_EVALUATION_COMPLETED_OFFSET','0'))
        workspace=Path(__file__).resolve().parents[2]
        self._assessments_enabled=log_dir is not None and Path(log_dir).resolve().is_relative_to(workspace/'logs')
        MicroduckOnPolicyRunner.__init__(self,env,train_cfg,log_dir,device,**kwargs)
        from mjlab_microduck.walking_telemetry import WalkingTelemetry
        self._telemetry=WalkingTelemetry(env.unwrapped)
        original=self.logger.log
        def log(*args,**kw):
            original(*args,**kw)
            step=kw['it']
            if self.logger.writer is not None:
                self._telemetry.write(self.logger.writer,step)
                completed=step-self._initial_iteration+1+self._assessment_completed_offset
                if (self._assessments_enabled and completed%self._assessment_cfg['interval']==0
                        and step!=self._final_iteration and step%self.cfg['save_interval']!=0):
                    # Native save cadence can be unaligned with a resumed start.
                    # Save via the same native method after the PPO update.
                    self.save(str(Path(self.logger.log_dir)/f'model_{step}.pt'))
                self._safe_poll(step)
                self.logger.writer.add_scalar('Metrics/independent_evaluation/background_active',int(self._assessment_process is not None),step)
                self.logger.writer.add_scalar('Metrics/independent_evaluation/queued_checkpoints',len(self._assessment_queue),step)
        self.logger.log=log
        original_writer_init=self.logger.init_logging_writer
        def initialize_writer():
            original_writer_init()
            if self.logger.log_dir is not None and not self._baseline_saved:
                next_iteration=self.current_learning_iteration
                if self._baseline_iteration is None:
                    self._baseline_iteration=next_iteration
                # The baseline is the exact loaded learner at its saved index;
                # the next actual PPO update uses the following index.
                self.current_learning_iteration=self._baseline_iteration
                self._saving_baseline=True
                try:
                    self.save(str(Path(self.logger.log_dir)/f'model_{self._baseline_iteration}.pt'))
                finally:
                    self._saving_baseline=False
                    self.current_learning_iteration=next_iteration
                self._baseline_saved=True
        self.logger.init_logging_writer=initialize_writer

    def load(self,path,load_cfg=None,strict=True,map_location=None):
        # Use the official velocity loader, without mixed-task post-load resets.
        result=MicroduckOnPolicyRunner.load(self,path,load_cfg,strict,map_location)
        if load_cfg is None or load_cfg.get('iteration',False):
            # Match the existing recovery resume convention: do not repeat the
            # completed checkpoint index. Native learn/load/save stay in use.
            self._baseline_iteration=self.current_learning_iteration
            self.current_learning_iteration+=1
        # Historical tracking experiments used a new-run course. Ordinary
        # velocity now keeps the curriculum counter restored by native load.
        if 'walking_tracking' in self.env.unwrapped.cfg.curriculum:
            self.env.unwrapped.common_step_counter=0
        self._last_assessment=-1
        return result

    def _safe_poll(self,iteration):
        if not self._assessments_enabled or getattr(self.logger,'writer',None) is None:
            return
        try:
            self._poll_assessment(iteration)
        except (OSError,ValueError,KeyError) as error:
            self.logger.writer.add_scalar(self.ASSESSMENT_NAMESPACE+'/evaluation_failed',1,iteration)
            print(f'[assessment] {error}; native training continues',flush=True)

    def save(self,path,infos=None):
        step=self.current_learning_iteration
        if self._baseline_saved and step==self._baseline_iteration and not self._saving_baseline:
            return
        MicroduckOnPolicyRunner.save(self,path,infos)
        completed=step-self._initial_iteration+1+self._assessment_completed_offset
        scheduled=self._saving_baseline or completed%self._assessment_cfg['interval']==0 or step==self._final_iteration
        if self._assessments_enabled and scheduled and step!=self._last_assessment:
            checkpoint=str(Path(path).resolve())
            if checkpoint!=self._assessment_checkpoint and checkpoint not in self._assessment_queue:
                self._assessment_queue.append(checkpoint)
            self._safe_poll(step)

    def learn(self,num_learning_iterations,init_at_random_ep_len=False):
        self._initial_iteration=self.current_learning_iteration
        self._final_iteration=self.current_learning_iteration+num_learning_iterations-1
        try:
            result=MicroduckOnPolicyRunner.learn(self,num_learning_iterations,init_at_random_ep_len)
            while self._assessments_enabled and (self._assessment_process is not None or self._assessment_queue):
                self._safe_poll(self.current_learning_iteration)
                time.sleep(1)
            self.logger.stop_logging_writer()
            return result
        finally:
            process=self._assessment_process
            if process is not None and process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
