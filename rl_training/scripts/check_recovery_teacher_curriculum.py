"""Check teacher progression and live profiles on CPU, without simulation/logs."""

from copy import deepcopy
import math
from types import SimpleNamespace
import unittest

import torch
import mjlab.tasks  # Load discovery before the robot/task config modules.

from mjlab_microduck.tasks import mdp
from mjlab_microduck.tasks.xgoduck_recovery_teacher_env_cfg import (
    RECOVERY_STAGES, make_xgoduck_recovery_teacher_env_cfg,
)


class Terms:
    def __init__(self, configs):
        self.configs = deepcopy(configs)

    def get_term_cfg(self, name):
        return self.configs[name]

    def get_term(self, name):
        return SimpleNamespace(cfg=self.configs[name])


class CurriculumChecks(unittest.TestCase):
    def setUp(self):
        cfg = make_xgoduck_recovery_teacher_env_cfg()
        self.cfg = cfg
        self.env = SimpleNamespace(
            device="cpu", num_envs=1536, common_step_counter=0,
            episode_length_buf=torch.zeros(1536,dtype=torch.long),
            event_manager=Terms(cfg.events), reward_manager=Terms(cfg.rewards),
            command_manager=Terms(cfg.commands),
        )
        self.state = mdp._recovery_teacher_state(self.env)

    def update(self, step, completed=True):
        self.env.common_step_counter = step
        ids = torch.arange(self.env.num_envs) if completed else torch.empty(0,dtype=torch.long)
        return mdp.recovery_teacher_curriculum(self.env,ids,RECOVERY_STAGES)

    def begin_stage(self, stage, step=96_000):
        mdp._recovery_teacher_advance(self.state,stage,step)
        self.update(step,completed=False)

    def episodes(self, counts, wins=None):
        self.state["labels"].fill_(-1)
        self.state["episode_stage"].fill_(self.state["stage"])
        self.state["success"].zero_()
        self.env.episode_length_buf.fill_(300)
        offset = 0
        for label,count in enumerate(counts):
            self.state["labels"][offset:offset+count] = label
            successes = count if wins is None else wins[label]
            self.state["success"][offset:offset+successes] = 1.
            offset += count

    def test_early_stages_advance_on_time_even_without_success(self):
        self.update(47_999,completed=False)
        self.assertEqual(self.state["stage"],0)
        self.update(48_000,completed=False)
        self.assertEqual(self.state["stage"],1)
        self.assertEqual(self.state["stage_start"],48_000)
        self.update(95_999,completed=False)
        self.assertEqual(self.state["stage"],1)
        self.update(96_000,completed=False)
        self.assertEqual(self.state["stage"],2)
        self.assertFalse(self.state["ready"])

    def test_delayed_reset_does_not_shift_second_deadline(self):
        self.update(48_120,completed=False)
        self.assertEqual(self.state["stage_start"],48_000)
        self.update(96_000,completed=False)
        self.assertEqual(self.state["stage"],2)

    def test_success_needs_samples_in_each_class_and_two_windows(self):
        self.begin_stage(2)
        self.episodes([256,256,256,256,255,0])
        self.update(100_800)
        self.assertEqual(self.state["passed_windows"],0)
        self.episodes([256,256,256,256,256,0])
        self.update(103_200)
        self.assertEqual(self.state["stage"],2)
        self.assertEqual(self.state["passed_windows"],1)
        self.update(105_600)
        self.assertEqual(self.state["stage"],3)
        self.assertEqual(self.state["samples"],[0.]*6)

    def test_failed_window_breaks_streak_and_old_stage_is_excluded(self):
        self.begin_stage(2)
        self.episodes([256,256,256,256,256,0])
        self.update(100_800)
        self.assertEqual(self.state["passed_windows"],1)
        self.episodes([256,256,256,256,256,0],wins=[256,256,256,256,0,0])
        self.update(103_200)
        self.assertEqual(self.state["passed_windows"],0)
        self.episodes([256,256,256,256,256,0])
        self.state["episode_stage"].fill_(1)
        self.update(105_600)
        self.assertEqual(self.state["passed_windows"],0)
        self.assertEqual(self.state["samples"],[0.]*6)

    def test_class_rates_use_their_own_numerators_and_denominators(self):
        self.begin_stage(2)
        counts = [100,200,300,250,150,0]
        wins = [100,160,180,100,30,0]
        self.episodes(counts,wins)
        result = self.update(100_800)
        for index,name in enumerate(mdp._RECOVERY_TEACHER_CLASSES):
            self.assertEqual(result[f"samples_{name}"],counts[index])
            self.assertAlmostEqual(result[f"success_{name}"],
                                   wins[index]/max(counts[index],1),places=6)
        self.assertEqual(self.state["passed_windows"],0)

    def test_normal_stage_requires_near_flat_samples(self):
        self.begin_stage(3)
        self.episodes([256,256,256,256,256,0])
        self.update(100_800)
        self.update(103_200)
        self.assertEqual(self.state["stage"],3)
        self.episodes([256]*6)
        self.update(105_600)
        self.update(108_000)
        self.assertEqual(self.state["stage"],4)

    def test_final_stage_needs_strict_rates_and_three_windows(self):
        self.begin_stage(4)
        self.episodes([256]*6,wins=[230]*6)
        self.update(100_800)
        self.assertFalse(self.state["ready"])
        self.assertEqual(self.state["passed_windows"],0)
        self.episodes([256]*6)
        self.update(103_200)
        self.update(105_600)
        self.assertFalse(self.state["ready"])
        self.update(108_000)
        self.assertTrue(self.state["ready"])

    def test_live_dr_and_pose_profiles_change_before_reset(self):
        self.update(0,completed=False)
        events = self.env.event_manager
        self.assertEqual(events.get_term_cfg("randomize_com").params["ranges"],(-.003,.003))
        self.begin_stage(4)
        self.assertEqual(events.get_term_cfg("randomize_com").params["ranges"],(-.006,.006))
        self.assertEqual(events.get_term_cfg("randomize_head_com").params["ranges"],(-.005,.005))
        self.assertEqual(events.get_term_cfg("randomize_joint_friction").params["scale_range"],(.85,1.15))
        self.assertEqual(events.get_term_cfg("randomize_armature").params["ranges"],(.85,1.15))
        self.assertEqual(events.get_term_cfg("push_robot").params["velocity_range"]["x"],(-.18,.18))
        # Manager copies, not the ineffective env config, must receive updates.
        self.assertEqual(self.cfg.events["randomize_com"].params["ranges"],(-.003,.003))
        ranges = self.env.command_manager.get_term("body_pose").cfg.ranges
        self.assertAlmostEqual(ranges[3][1],math.radians(10))
        self.update(96_001,completed=False)
        self.assertEqual(events.get_term_cfg("randomize_com").params["ranges"],(-.006,.006))

    def test_posture_sampling_has_zero_and_varied_targets(self):
        torch.manual_seed(42)
        for stage in RECOVERY_STAGES:
            for key in ("head_ranges","body_ranges"):
                term = object.__new__(mdp.UniformPoseCommand)
                term.cfg = SimpleNamespace(ranges=stage[key],zero_command_prob=.3)
                # Base manager properties read the attached environment.
                term._env = SimpleNamespace(device="cpu",num_envs=2048)
                term._command = torch.zeros(2048,len(stage[key]))
                term._resample_command(torch.arange(2048))
                zero_fraction = float((term._command==0).all(dim=1).float().mean())
                self.assertGreater(zero_fraction,.2)
                self.assertLess(zero_fraction,.4)
                for i,(low,high) in enumerate(stage[key]):
                    self.assertTrue(bool((term._command[:,i]>=low).all()))
                    self.assertTrue(bool((term._command[:,i]<=high).all()))

    def test_push_changes_horizontal_velocity_only(self):
        velocities = torch.ones(4,6)
        captured = {}
        robot = SimpleNamespace(data=SimpleNamespace(root_link_vel_w=velocities),
            write_root_link_velocity_to_sim=lambda v,env_ids:captured.update(value=v.clone()))
        env = SimpleNamespace(device="cpu",scene={"robot":robot})
        term = self.cfg.events["push_robot"]
        term.func(env,torch.arange(4),**term.params)
        self.assertTrue(torch.equal(captured["value"][:,2:],torch.ones(4,4)))
        self.assertTrue(bool((captured["value"][:,:2]-1.).abs().le(.040001).all()))

    def test_body_tracking_rewards_commanded_pose_only_near_standing(self):
        command = torch.zeros(2,6)
        command[:,2] = .005
        data = SimpleNamespace(root_link_pos_w=torch.tensor([[0.,0.,.05],[0.,0.,.144439]]),
            root_link_quat_w=torch.tensor([[1.,0.,0.,0.]]*2),
            site_pos_w=torch.zeros(2,2,3),
            site_quat_w=torch.tensor([[[1.,0.,0.,0.]]*2]*2))
        class Scene(dict):
            terrain = SimpleNamespace(env_origins=torch.zeros(2,3))
        env = SimpleNamespace(scene=Scene(robot=SimpleNamespace(data=data)),
            command_manager=SimpleNamespace(get_command=lambda name:command))
        params = dict(self.cfg.rewards["body_pose_tracking"].params)
        params["feet_cfg"] = SimpleNamespace(site_ids=slice(None))
        correct = mdp.recovery_teacher_body_tracking(env,**params)
        self.assertEqual(float(correct[0]),0.)
        command[:,2] = -.01
        incorrect = mdp.recovery_teacher_body_tracking(env,**params)
        self.assertGreater(float(correct[1]),float(incorrect[1]))


class SuccessMetricChecks(unittest.TestCase):
    """Exercise the real metric on synthetic CPU inputs, without physics."""

    def setUp(self):
        class Scene(dict):
            terrain = SimpleNamespace(env_origins=torch.zeros(3,3))
        self.data = SimpleNamespace(
            root_link_pos_w=torch.tensor([[0.,0.,.139439]]*3),
            root_link_quat_w=torch.tensor([[1.,0.,0.,0.]]*3),
        )
        self.force = torch.zeros(3,2,3)
        self.force[:,:,2] = 2.
        self.env = SimpleNamespace(
            device="cpu",num_envs=3,step_dt=.02,
            scene=Scene(robot=SimpleNamespace(data=self.data),
                        feet_ground_contact=SimpleNamespace(
                            data=SimpleNamespace(force=self.force))),
        )
        self.state = mdp._recovery_teacher_state(self.env)

    def tick(self):
        return mdp.recovery_teacher_success_metric(
            self.env,height=.120439,tilt_deg=20.,hold_s=1.,foot_force_min=.2)

    def test_one_second_is_fifty_control_steps_without_extra_scaling(self):
        for _ in range(49):
            self.assertTrue(bool((self.tick()==0.).all()))
        self.assertTrue(bool((self.tick()==1.).all()))

    def test_brief_foot_unloading_rejects_an_otherwise_upright_episode(self):
        # Env 0 remains supported, env 1 unloads one foot every 0.8 seconds,
        # env 2 unloads once near episode end. All stay tall and upright.
        recovered_once = torch.zeros(3,dtype=torch.bool)
        for step in range(300):
            self.force[:,:,2] = 2.
            if step%40 == 39:
                self.force[1,0,2] = 0.
            if step == 280:
                self.force[2,0,2] = 0.
            success = self.tick()
            recovered_once |= success.bool()
        self.assertEqual(success.tolist(),[1.,0.,0.])
        self.assertEqual(recovered_once.tolist(),[True,False,True])
        self.assertTrue(bool((self.data.root_link_pos_w[:,2]>=.120439).all()))

    def test_falling_clears_success_and_envs_are_independent(self):
        for _ in range(50):
            self.tick()
        self.data.root_link_pos_w[1,2] = .05
        self.data.root_link_quat_w[2] = torch.tensor([0.,1.,0.,0.])
        self.assertEqual(self.tick().tolist(),[1.,0.,0.])

    def test_diagnostic_separates_pose_from_terminal_double_support(self):
        from diagnose_recovery_success import Observer, summarize
        observer = Observer()
        observer.active = True
        for step in range(300):
            self.force[:,:,2] = 2.
            if step%40 == 39:
                self.force[1,0,2] = 0.
            if step == 280:
                self.force[2,0,2] = 0.
            observer(self.env,height=.120439,tilt_deg=20.,hold_s=1.,foot_force_min=.2)
        self.state["labels"].fill_(0)
        trace = torch.stack(observer.rows)
        trace[:,:,0] = 0.
        dones = torch.zeros(300,3,dtype=torch.bool)
        dones[-1] = True
        result = summarize(trace,dones,.02)["overall"]
        self.assertEqual(result["episodes"],3)
        self.assertAlmostEqual(result["end_strict"],1/3)
        self.assertEqual(result["end_pose_1s"],1.)
        self.assertAlmostEqual(result["ever_strict"],2/3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
