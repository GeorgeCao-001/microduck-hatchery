"""CPU checks for quiet tails, stage continuation and Web resume records.

No simulator, rendering, training process or workspace log is created.
"""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import torch
import mjlab.tasks

from mjlab_microduck import recovery_resume as resume
from mjlab_microduck.run_manifest import begin_run
from mjlab_microduck.tasks import mdp, MicroduckOnPolicyRunner
from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import (
    RECOVERY_STAGES, make_xgoduck_recovery_teacher_env_cfg,
)
from check_recovery_teacher_curriculum import Terms
from start_training import parse_args


class ResumeChecks(unittest.TestCase):
    def test_quiet_tail_filters_each_episode_and_preserves_other_velocities(self):
        writes = []
        velocities = torch.ones(6,6)
        robot = SimpleNamespace(data=SimpleNamespace(root_link_vel_w=velocities),
            write_root_link_velocity_to_sim=lambda v,env_ids:
                writes.append((env_ids.clone(),v.clone())))
        env = SimpleNamespace(device="cpu",num_envs=6,max_episode_length=300,
            step_dt=.02,episode_length_buf=torch.tensor([0,199,200,224,225,299]),
            scene={"robot":robot})
        for tail,expected in ((2.,[0,1]),(1.5,[0,1,2,3])):
            mdp.recovery_teacher_push_with_quiet_tail(
                env,None,{"x":(.04,.04),"y":(-.04,-.04)},quiet_tail_s=tail)
            ids,value = writes[-1]
            self.assertEqual(ids.tolist(),expected)
            self.assertTrue(torch.equal(value[:,2:],velocities[ids,2:]))
            self.assertTrue(torch.allclose(value[:,0],torch.full((len(ids),),1.04)))
        before = len(writes)
        mdp.recovery_teacher_push_with_quiet_tail(
            env,slice(4,None),{"x":(.04,.04)},quiet_tail_s=1.5)
        self.assertEqual(len(writes),before)
        # Existing task factory/current run retain their original push event.
        original = make_xgoduck_recovery_teacher_env_cfg().events["push_robot"]
        self.assertNotIn("quiet_tail_s",original.params)
        self.assertNotEqual(original.func,mdp.recovery_teacher_push_with_quiet_tail)

    def test_log_reader_uses_selected_checkpoint_and_complete_blocks(self):
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            log = Path(tmp)/"stdout.log"
            log.write_text(
                "Learning iteration 1999/10000\n"
                "Curriculum/recovery_teacher/stage: 0.0417\nIteration time: 2.0s\n"
                "Learning iteration 2000/10000\n"
                "Curriculum/recovery_teacher/stage: 1.0000\nIteration time: 2.0s\n"
                "Learning iteration 2001/10000\n"
                "Curriculum/recovery_teacher/stage: 2.0000\n")
            rows = resume.read_log_records(log,1999)
            self.assertEqual(len(rows),1)
            state = resume.state_from_log(rows,1999,48000,24,RECOVERY_STAGES)
            self.assertEqual((state["stage"],state["stage_start"]),(1,48000))
            self.assertTrue(state["stage_start_exact"])
            self.assertEqual(len(resume.read_log_records(log,2001)),2)

    def test_later_stage_clock_uses_its_logged_promotion(self):
        rows = [{"iteration":4100,"stage":2.},
                {"iteration":4199,"stage":2.0417},
                {"iteration":4250,"stage":3.}]
        state = resume.state_from_log(rows,4250,4251*24,24,RECOVERY_STAGES)
        self.assertEqual((state["stage"],state["stage_start"]),(3,4200*24))
        self.assertFalse(state["stage_start_exact"])

    def make_artifacts(self, root, saved=None, source_tail=0.):
        run = root/"logs/teacher"
        run.mkdir(parents=True)
        effective = {"task_id":resume.TEACHER_TASK,
            "env":{"curriculum":{"recovery_teacher":{"params":{
                "stages":RECOVERY_STAGES,"steps_per_iteration":24}}}},
            "recovery_recipe":{"push_quiet_tail_s":source_tail}}
        manifest = begin_run(run,task_id=resume.TEACHER_TASK,policy_name="cpu-check",
            experiment_name="teacher",algorithm="PPO",effective_config=effective,
            start_index=0,planned_iterations=10000)
        info = {"env_state":{"common_step_counter":96024}}
        if saved is not None:
            info["recovery_teacher"] = saved
        checkpoint = run/"model_4000.pt"
        torch.save({"actor_state_dict":{"weight":torch.ones(1)},
            "critic_state_dict":{"weight":torch.ones(1)},
            "optimizer_state_dict":{"state":{}},"iter":4000,"infos":info},checkpoint)
        logs = root/"run_logs"
        logs.mkdir()
        log = logs/"cpu.log"
        log.write_text("Learning iteration 4000/10000\n"
            "Curriculum/recovery_teacher/stage: 2.0000\n"
            "Curriculum/recovery_teacher/passed_windows: 1.0000\nIteration time: 2s\n"
            "Learning iteration 5000/10000\n"
            "Curriculum/recovery_teacher/stage: 4.0000\nIteration time: 2s\n")
        (logs/"cpu_web.json").write_text(json.dumps({"run_directory":str(run),
                                                   "stdout_log":str(log)}))
        return checkpoint,manifest

    def test_legacy_checkpoint_restores_stage_from_matching_log_and_fresh_window(self):
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            root = Path(tmp)
            checkpoint,manifest = self.make_artifacts(root)
            with patch.object(resume,"WORKSPACE",root):
                loaded,plan,_ = resume.prepare_resume(checkpoint)
            self.assertEqual(plan["iteration_start"],4001)
            self.assertEqual(plan["parent_run_id"],manifest["run_id"])
            self.assertEqual(plan["curriculum_state"]["stage"],2)
            self.assertEqual(plan["curriculum_state"]["stage_start"],96000)
            self.assertEqual(plan["curriculum_state"]["passed_windows"],0)
            self.assertEqual(plan["push_quiet_tail_s"],2.)
            self.assertEqual(plan["window_restart_reason"],"push timing changed")
            self.assertIn("optimizer_state_dict",loaded)

    def test_saved_closed_windows_survive_only_under_same_push_conditions(self):
        saved = {"schema_version":1,"stage":4,"stage_start":96000,
            "common_step_counter":96024,"passed_windows":3,"ready":True,
            "rates":[1.]*6,"samples":[256.]*6}
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            root = Path(tmp)
            checkpoint,_ = self.make_artifacts(root,saved,2.)
            with patch.object(resume,"WORKSPACE",root):
                _,same,_ = resume.prepare_resume(checkpoint)
                _,changed,_ = resume.prepare_resume(checkpoint,quiet_tail_s=1.5)
            self.assertTrue(same["curriculum_state"]["ready"])
            self.assertEqual(same["curriculum_state"]["passed_windows"],3)
            self.assertFalse(changed["curriculum_state"]["ready"])
            self.assertEqual(changed["curriculum_state"]["passed_windows"],0)
            self.assertEqual(changed["curriculum_state"]["stage"],4)

    def test_source_initial_episode_randomization_is_preserved(self):
        from rsl_rl.runners import OnPolicyRunner
        from tensordict import TensorDict
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            root = Path(tmp)
            checkpoint,_ = self.make_artifacts(root)
            with patch.object(resume,"WORKSPACE",root):
                _,plan,_ = resume.prepare_resume(checkpoint)
        self.assertTrue(plan["initial_episode_length_randomization"])
        # Exercise the real RSL initialization with zero learning iterations:
        # CPU buffers only, no simulator, optimization or log writer.
        count = 512
        env = SimpleNamespace(episode_length_buf=torch.zeros(count,dtype=torch.long),
            max_episode_length=300,get_observations=lambda:
                TensorDict({"actor":torch.zeros(count,1)},batch_size=[count]))
        runner = object.__new__(OnPolicyRunner)
        runner.env = env
        runner.device = "cpu"
        runner.alg = SimpleNamespace(train_mode=lambda:None)
        runner.is_distributed = False
        runner.current_learning_iteration = plan["iteration_start"]
        runner.logger = SimpleNamespace(writer=None,init_logging_writer=lambda:None)
        runner.learn(0,init_at_random_ep_len=plan["initial_episode_length_randomization"])
        self.assertGreater(env.episode_length_buf.unique().numel(),100)
        self.assertTrue(bool(((env.episode_length_buf>=0)&(env.episode_length_buf<300)).all()))
        self.assertEqual(runner.current_learning_iteration,4001)

    def test_load_preserves_learner_and_applies_recovered_profile_before_new_episodes(self):
        cfg = make_xgoduck_recovery_teacher_env_cfg()
        env = SimpleNamespace(device="cpu",num_envs=6,common_step_counter=0,
            episode_length_buf=torch.full((6,),200,dtype=torch.long),
            event_manager=Terms(cfg.events),reward_manager=Terms(cfg.rewards),
            command_manager=Terms(cfg.commands))
        state = mdp._recovery_teacher_state(env)
        state["counts"].fill_(123);state["wins"].fill_(100)
        state["labels"].fill_(1);state["success"].fill_(1)
        observed = []
        def reset():
            mdp.recovery_teacher_curriculum(env,torch.arange(6),RECOVERY_STAGES)
            observed.append(env.event_manager.get_term_cfg("push_robot").params["velocity_range"])
        env.reset = reset
        calls = []
        def algorithm_load(content,load_cfg,strict):
            calls.append((content,load_cfg,strict))
            alg.optimizer.param_groups = content["optimizer_state_dict"]["param_groups"]
            return True
        alg = SimpleNamespace(learning_rate=.001,
            optimizer=SimpleNamespace(param_groups=[{"lr":.001}]),load=algorithm_load)
        runner = SimpleNamespace(alg=alg,env=SimpleNamespace(unwrapped=env),
                                 current_learning_iteration=0,device="cpu")
        plan = {"checkpoint_iteration":6000,"iteration_start":6001,"common_step_counter_start":6001*24,
            "curriculum_state":{"stage":4,"stage_start":5000*24,
                "passed_windows":0,"ready":False,"rates":[0.]*6,"samples":[0.]*6}}
        loaded = {"iter":6000,"infos":{"env_state":{"common_step_counter":6001*24}},
                  "actor_state_dict":{},"critic_state_dict":{},
                  "optimizer_state_dict":{"param_groups":[{"lr":.0002}]}}
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            checkpoint = Path(tmp)/"model_6000.pt"
            torch.save(loaded,checkpoint)
            resume.load_stage_resume(runner,checkpoint,plan)
        self.assertEqual(calls[0][0],loaded)
        self.assertIsNone(calls[0][1])  # Official default: load the whole learner.
        self.assertTrue(calls[0][2])
        self.assertEqual(runner.current_learning_iteration,6001)
        self.assertEqual(alg.learning_rate,.0002)
        self.assertEqual((state["stage"],state["stage_start"]),(4,120000))
        self.assertEqual(state["last_window"],6001*24)
        self.assertEqual(float(state["counts"].sum()),0.)
        self.assertEqual(observed,[{"x":(-.18,.18),"y":(-.18,.18)}])
        self.assertEqual(env.event_manager.get_term_cfg("randomize_com").params["ranges"],(-.006,.006))
        self.assertEqual(env.episode_length_buf.tolist(),[0]*6)

    def test_future_save_includes_exact_course_state_without_partial_counts(self):
        env = SimpleNamespace(device="cpu",num_envs=6,common_step_counter=120024)
        state = mdp._recovery_teacher_state(env)
        state.update(stage=3,stage_start=111000,passed_windows=1)
        runner = object.__new__(MicroduckOnPolicyRunner)
        runner.env = SimpleNamespace(unwrapped=env)
        parent = MicroduckOnPolicyRunner.__mro__[1]
        with patch.object(parent,"save") as save:
            runner.save("/tmp/unused-teacher-checkpoint.pt",{"custom":42})
        info = save.call_args.args[1]
        self.assertEqual(info["custom"],42)
        saved = info["recovery_teacher"]
        self.assertEqual((saved["stage"],saved["stage_start"],saved["passed_windows"]),(3,111000,1))
        self.assertEqual(saved["common_step_counter"],120024)
        self.assertNotIn("counts",saved)
        self.assertNotIn("labels",saved)

    def test_launcher_parses_resume_as_additional_iterations_without_launching(self):
        args = parse_args(["--resume-checkpoint","/tmp/example.pt",
                           "--push-quiet-tail-s","1.5","--iterations","5000",
                           "--inspect-resume"])
        self.assertEqual(args.iterations,5000)
        self.assertEqual(args.push_quiet_tail_s,1.5)
        self.assertTrue(args.inspect_resume)
        with tempfile.TemporaryDirectory(prefix="teacher-resume-check-",dir="/tmp") as tmp:
            record = begin_run(tmp,task_id=resume.TEACHER_TASK,policy_name="resume-check",
                experiment_name="teacher",algorithm="PPO",effective_config={"test":True},
                start_index=4001,planned_iterations=5000,resume={"parent_run_id":"source-run"})
            self.assertEqual(record["iteration"],{"counter_kind":"zero_based_absolute",
                "start_index":4001,"planned_this_run":5000})
            self.assertEqual(record["resume"]["parent_run_id"],"source-run")


if __name__ == "__main__":
    unittest.main(verbosity=2)
