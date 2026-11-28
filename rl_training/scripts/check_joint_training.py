"""CPU-only checks of the confirmed joint recipe; no physics or task training."""

from copy import deepcopy
from dataclasses import asdict
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

import torch
from tensordict import TensorDict
import mjlab.tasks
from mjlab_microduck.tasks import mdp
from mjlab_microduck.tasks.teacher_guidance import PpoWithTeachers, teacher_identities
from mjlab_microduck.tasks.xgoduck_velstand_env_cfg import (
    BC_CONFIG, COURSE, RECOVERY_CRITERIA, RESET_CATALOG, SAMPLING_STAGES,
    STUDENT_INITIAL, XgoduckVelStandRlCfg, make_xgoduck_velstand_env_cfg,
)
from mjlab_microduck.mixed_evaluation import preserve_rng, report_for_records, wilson

torch.set_num_threads(2)


def fake_env(count=6):
    catalog = json.loads(RESET_CATALOG.read_text())
    dimension = len(catalog["groups"]["standing"][0])
    qpos = torch.zeros(count, dimension)
    qpos[:, 3] = 1.
    robot = SimpleNamespace(joint_names=catalog["joint_names"], data=SimpleNamespace(
        root_link_pos_w=qpos[:, :3], root_link_quat_w=qpos[:, 3:7]))
    class Scene(dict):
        @property
        def terrain(self):
            return self["terrain"]
    return SimpleNamespace(device="cpu", num_envs=count, step_dt=.02, common_step_counter=0,
        episode_length_buf=torch.zeros(count, dtype=torch.long),
        sim=SimpleNamespace(data=SimpleNamespace(qpos=qpos, qvel=torch.zeros(count, dimension-1))),
        scene=Scene(robot=robot, terrain=SimpleNamespace(env_origins=torch.zeros(count, 3))))


def tick(env):
    env.common_step_counter += 1
    env.episode_length_buf += 1


class RecoveryChecks(unittest.TestCase):
    def test_reset_labels_arm_recovery_but_not_standing(self):
        env = fake_env(64)
        for label in range(6):
            mdp.joint_catalog_reset(env, None, str(RESET_CATALOG), SAMPLING_STAGES, 4, label)
            state = mdp._joint_recovery_state(env)
            self.assertEqual(int(state["attempts"].sum()), 0 if label == 0 else 64)
            self.assertTrue(torch.isfinite(env.sim.data.qpos).all())
            self.assertTrue((mdp._recovery_teacher_state(env)["labels"] == label).all())

    def test_reward_release_and_count_share_one_clock_without_foot_sensor(self):
        env = fake_env(1)
        env.sim.data.qpos[:, 2] = .14
        state = mdp._joint_recovery_state(env)
        state["active"].fill_(True)
        state["attempts"].fill_(1)
        for _ in range(24):
            tick(env)
            self.assertEqual(mdp.joint_recovery_bounty(env, **RECOVERY_CRITERIA).item(), 0)
            self.assertEqual(mdp.joint_fallen_tax(env, **RECOVERY_CRITERIA).item(), 1)
            self.assertEqual(mdp.joint_recovery_completions(env, **RECOVERY_CRITERIA).item(), 0)
        self.assertAlmostEqual(state["hold"].item(), .48, places=5)
        tick(env)
        self.assertEqual(mdp.joint_recovery_bounty(env, **RECOVERY_CRITERIA).item(), 1)
        self.assertEqual(mdp.joint_fallen_tax(env, **RECOVERY_CRITERIA).item(), 0)
        self.assertEqual(mdp.joint_recovery_completions(env, **RECOVERY_CRITERIA).item(), 1)
        tick(env)
        self.assertEqual(mdp.joint_recovery_bounty(env, **RECOVERY_CRITERIA).item(), 0)

    def test_natural_fall_and_one_bounty_per_episode(self):
        env = fake_env(1)
        env.sim.data.qpos[:, 2] = .08
        env.sim.data.qpos[:, 3:7] = torch.tensor([2**-.5, 2**-.5, 0., 0.])
        for _ in range(25):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        state = mdp._joint_recovery_state(env)
        self.assertEqual(state["attempts"].item(), 1)
        env.sim.data.qpos[:, 2] = .14
        env.sim.data.qpos[:, 3:7] = torch.tensor([1., 0., 0., 0.])
        for _ in range(25):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        self.assertTrue(state["bounty"].item())
        env.sim.data.qpos[:, 3:7] = torch.tensor([2**-.5, 2**-.5, 0., 0.])
        for _ in range(25):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        env.sim.data.qpos[:, 3:7] = torch.tensor([1., 0., 0., 0.])
        for _ in range(25):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        self.assertEqual(state["completions"].item(), 2)
        self.assertFalse(state["bounty"].item())

    def test_training_attempt_is_not_cut_off_by_assessment_budget(self):
        env = fake_env(2)
        state = mdp._joint_recovery_state(env)
        state["active"].fill_(True)
        state["attempts"].fill_(1)
        env.sim.data.qpos[:, 2] = .08
        for _ in range(375):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        env.sim.data.qpos[0, 2] = .14
        for _ in range(25):
            tick(env); mdp.joint_recovery_update(env, **RECOVERY_CRITERIA)
        self.assertEqual(state["completions"].tolist(), [1., 0.])
        self.assertEqual(state["failed"].tolist(), [False, False])
        self.assertTrue(state["active"][1])


class RecipeChecks(unittest.TestCase):
    def test_shared_criteria_and_single_confirmed_push(self):
        for play in (False, True):
            cfg = make_xgoduck_velstand_env_cfg(play=play)
            for name in ("fallen_tax", "recovery_success"):
                self.assertEqual(cfg.rewards[name].params, RECOVERY_CRITERIA)
            self.assertIs(cfg.terminations["fallen_too_long"].func, mdp.fallen_too_long)
            self.assertEqual(cfg.terminations["fallen_too_long"].params["max_duration_s"], 8.)
            pushes = [name for name in cfg.events if "push" in name]
            self.assertEqual(pushes, ["topple_push"])
            self.assertEqual(cfg.events["topple_push"].params["velocity_range"], {"x":(-.14,.14), "y":(-.14,.14)})
            self.assertTrue(cfg.observations["actor"].enable_corruption if not play else True)

    def test_scheduled_probabilities_and_near_flat_coverage(self):
        self.assertEqual([row[0] for row in COURSE], [0,150,700,1000,1400])
        for (_, prone, crouch), stage in zip(COURSE, SAMPLING_STAGES):
            self.assertAlmostEqual(sum(stage["probabilities"]), 1.)
            self.assertAlmostEqual(stage["probabilities"][1], crouch)
            self.assertAlmostEqual(sum(stage["probabilities"][2:]), prone)
        self.assertGreater(SAMPLING_STAGES[-1]["probabilities"][-1], 0)
        cfg = make_xgoduck_velstand_env_cfg()
        self.assertNotIn("recovery_teacher", cfg.curriculum)
        self.assertEqual(cfg.curriculum["prone_init_prob"].params["param_stages"][-1]["step"], 1400*24)

    def test_statistical_denominator_excludes_standing_and_refall_is_separate(self):
        records = [{"class":"standing","success":False,"failed":False,"refell":False},
                   {"class":"front","success":True,"failed":False,"refell":True,"recovery_s":1.},
                   {"class":"front","success":False,"failed":True,"refell":False,"recovery_s":None}]
        report = report_for_records(records)
        self.assertEqual(report["overall"]["attempts"], 2)
        self.assertEqual(report["overall"]["success_rate"], .5)
        self.assertEqual(report["classes"]["front"]["follow_no_refall_rate"], 0.)
        self.assertNotIn("success_rate", report["classes"]["standing"])
        self.assertEqual(wilson(0,0), (None,None))
        low, high = wilson(128,256)
        self.assertLess(low,.5); self.assertGreater(high,.5)

    def test_assessment_rng_does_not_change_next_training_sample(self):
        torch.manual_seed(91)
        before = torch.get_rng_state().clone()
        with preserve_rng("cpu"):
            torch.manual_seed(1042)
            torch.randn(100)
        self.assertTrue(torch.equal(before,torch.get_rng_state()))


class TeacherChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.obs = TensorDict({"actor": torch.zeros(128,61), "critic":torch.zeros(128,74)}, batch_size=[128])
        cls.obs["actor"][:,5] = -1.
        cls.obs["actor"][:64,3] = 1.
        cls.obs["actor"][:64,5] = 0.
        cls.env = SimpleNamespace(num_envs=128, num_actions=14)
        cls.env.cfg = make_xgoduck_velstand_env_cfg()
        cls.env.unwrapped = cls.env
        cls.env.get_observations = lambda: cls.obs

    def make_algorithm(self):
        from mjlab_microduck.tasks import JointOnPolicyRunner
        return JointOnPolicyRunner(self.env, asdict(XgoduckVelStandRlCfg), None, "cpu").alg

    def test_real_student_warmstart_exact_and_frozen_teachers_unchanged_by_bc(self):
        spec = importlib.util.spec_from_file_location("joint_train_entry", Path(__file__).with_name("train_velocity.py"))
        entry = importlib.util.module_from_spec(spec); spec.loader.exec_module(entry)
        alg = self.make_algorithm()
        runner = SimpleNamespace(alg=alg, env=SimpleNamespace(unwrapped=SimpleNamespace(common_step_counter=999)), current_learning_iteration=999)
        loaded = torch.load(STUDENT_INITIAL,map_location="cpu",weights_only=False)
        entry.load_warmstart_actor(runner,loaded)
        for key,value in loaded["actor_state_dict"].items():
            self.assertTrue(torch.equal(value,alg.actor.state_dict()[key]),key)
        self.assertEqual(runner.current_learning_iteration,0)
        self.assertEqual(runner.env.unwrapped.common_step_counter,0)
        self.assertEqual(len(alg.optimizer.state),0)
        teachers = [{key:value.clone() for key,value in model.state_dict().items()} for model in (alg.expert,alg.anchor)]
        for group in self.obs.keys():
            alg.storage.observations[group].copy_(self.obs[group].unsqueeze(0))
        stats = alg._bc_update()
        self.assertTrue(math_isfinite(stats["teacher_bc"]))
        for model,original in zip((alg.expert,alg.anchor),teachers):
            self.assertTrue(all(not parameter.requires_grad for parameter in model.parameters()))
            for key,value in model.state_dict().items():self.assertTrue(torch.equal(value,original[key]),key)
        saved = alg.save()
        with tempfile.TemporaryDirectory(prefix="xgoduck_joint_cpu_",dir="/tmp") as directory:
            checkpoint = Path(directory)/"model.pt"
            torch.save(saved,checkpoint)
            restored = self.make_algorithm()
            restored.load(torch.load(checkpoint,map_location="cpu",weights_only=False),None,True)
            for key,value in alg.actor.state_dict().items():self.assertTrue(torch.equal(value,restored.actor.state_dict()[key]),key)
            self.assertEqual(len(alg.bc_optimizer.state),len(restored.bc_optimizer.state))
            self.assertEqual(restored.teacher_ids,teacher_identities(BC_CONFIG))


def math_isfinite(value):
    import math
    return math.isfinite(value)


if __name__ == "__main__":
    unittest.main(verbosity=2)
