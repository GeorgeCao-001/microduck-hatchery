"""Audit source-based continuation on CPU; no simulation, launch or run logs."""

from copy import deepcopy
import dataclasses
import json
from pathlib import Path
import runpy
import unittest

import mjlab.tasks
from mjlab.scripts.train import TrainConfig
from mjlab_microduck.frozen_config import (
    build_resume_config, config_differences, json_config, mapping_orders,
)
from mjlab_microduck.recovery_resume import TEACHER_TASK
from start_training import parse_args, inherit_launch_values


WORKSPACE = Path(__file__).resolve().parents[1]
SOURCE = WORKSPACE/"logs/rsl_rl/xgoduck_recovery_teacher/2026-10-12_01-54-39_czq_xgoduck_recovery_teacher_v2_4096env_10000iter_gpu1"


class FrozenConfigChecks(unittest.TestCase):
    def setUp(self):
        self.parent = json.loads((SOURCE/"params/effective_config.json").read_text())
        self.template = TrainConfig.from_task(TEACHER_TASK)

    def build(self,template=None,parent=None):
        return build_resume_config(template or self.template,parent or self.parent,
            iterations=12000,run_name="cpu_source_config_check",quiet_tail_s=2.,source_run_dir=SOURCE)

    def test_parent_values_and_only_declared_differences(self):
        cfg,changes = self.build()
        fields = {field.name:self.parent[field.name] for field in dataclasses.fields(cfg)}
        self.assertEqual(config_differences(fields,json_config(cfg)),changes)
        self.assertEqual({item["path"] for item in changes},{
            "agent.max_iterations","agent.run_name","agent.resume","agent.load_run",
            "env.events.push_robot.func.callable","env.events.push_robot.params.quiet_tail_s"})
        runpy.run_path(str(WORKSPACE/"scripts/train_velocity.py"))["validate_stage_resume"](TEACHER_TASK,cfg,self.parent)
        self.assertIsNone(self.template.env.seed)

    def test_changed_current_defaults_do_not_enter_the_resume(self):
        self.template.agent.algorithm.learning_rate = .123
        self.template.env.episode_length_s = 42.
        self.template.env.rewards["body_pose_tracking"].weight = 123.
        self.template.env.observations["actor"].enable_corruption = False
        terms = self.template.env.observations["actor"].terms
        self.template.env.observations["actor"].terms = dict(reversed(list(terms.items())))
        cfg,_ = self.build()
        self.assertEqual(cfg.agent.algorithm.learning_rate,self.parent["agent"]["algorithm"]["learning_rate"])
        self.assertEqual(cfg.env.episode_length_s,6.)
        self.assertEqual(cfg.env.rewards["body_pose_tracking"].weight,self.parent["env"]["rewards"]["body_pose_tracking"]["weight"])
        self.assertTrue(cfg.env.observations["actor"].enable_corruption)
        self.assertEqual(list(cfg.env.observations["actor"].terms),[
            "base_ang_vel","projected_gravity","joint_pos","joint_vel",
            "actions","command","head_command","body_command"])

    def test_order_metadata_supports_future_sorted_snapshots(self):
        cfg,_ = self.build()
        parent = {**self.parent,**json_config(cfg)}
        parent["config_mapping_orders"] = mapping_orders(json_config(cfg))
        sorted_parent = json.loads(json.dumps(parent,sort_keys=True))
        resumed,_ = build_resume_config(self.template,sorted_parent,
            iterations=12000,run_name=cfg.agent.run_name,quiet_tail_s=2.)
        self.assertEqual(json_config(resumed),json_config(cfg))
        self.assertEqual(list(resumed.env.observations["actor"].terms),list(cfg.env.observations["actor"].terms))
        self.assertEqual(list(resumed.env.observations["critic"].terms),list(cfg.env.observations["critic"].terms))

    def test_later_curriculum_and_success_rules_are_inherited(self):
        cfg,_ = self.build()
        actual = json_config(cfg.env)
        for key in ("curriculum","metrics","rewards","commands","actions","sim","terminations"):
            self.assertEqual(actual[key],self.parent["env"][key])

    def test_launcher_inherits_omitted_controls(self):
        parent = deepcopy(self.parent)
        parent["env"]["scene"]["num_envs"] = 1024
        parent["agent"].update(seed=7,save_interval=37,max_iterations=9000)
        args = inherit_launch_values(parse_args(["--resume-checkpoint","/tmp/cpu-only.pt"]),parent)
        self.assertEqual((args.num_envs,args.seed,args.save_interval,args.iterations,args.gpu),(1024,7,37,9000,1))

    def test_fresh_launcher_defaults_remain_available(self):
        args = inherit_launch_values(parse_args([]))
        self.assertEqual((args.num_envs,args.seed,args.save_interval,args.iterations,args.gpu),(4096,42,250,10000,1))

    def test_official_checkpoint_selector_resolves_exact_source(self):
        import re
        from mjlab.utils.os import get_checkpoint_path
        cfg,_ = self.build()
        cfg.agent.load_checkpoint = "^"+re.escape("model_8000.pt")+"$"
        self.assertEqual(get_checkpoint_path(SOURCE.parent,cfg.agent.load_run,cfg.agent.load_checkpoint),SOURCE/"model_8000.pt")

    def test_official_loader_restores_real_source_network_and_optimizer(self):
        from types import SimpleNamespace
        import torch
        from tensordict import TensorDict
        from rsl_rl.models import MLPModel
        from rsl_rl.algorithms import PPO
        from rsl_rl.storage import RolloutStorage
        from mjlab.rl import MjlabOnPolicyRunner
        source = torch.load(SOURCE/"model_8000.pt",map_location="cpu",weights_only=False)
        dims = {key:source[key+"_state_dict"]["obs_normalizer._mean"].shape[-1] for key in ("actor","critic")}
        obs = TensorDict({key:torch.zeros(4,width) for key,width in dims.items()},batch_size=[4])
        agent = self.parent["agent"]
        def model(key,width):
            config = deepcopy(agent[key])
            return MLPModel(obs,agent["obs_groups"],key,width,**{
                field:config[field] for field in ("hidden_dims","activation","obs_normalization","distribution_cfg")})
        params = deepcopy(agent["algorithm"])
        params.pop("class_name");params.pop("share_cnn_encoders")
        alg = PPO(model("actor",14),model("critic",1),
            RolloutStorage("rl",4,24,obs,[14],"cpu"),device="cpu",**params)
        raw = SimpleNamespace(common_step_counter=0)
        runner = SimpleNamespace(alg=alg,env=SimpleNamespace(unwrapped=raw),current_learning_iteration=0)
        MjlabOnPolicyRunner.load(runner,str(SOURCE/"model_8000.pt"),map_location="cpu")
        for key in ("actor","critic"):
            self.assertTrue(all(torch.equal(value,source[key+"_state_dict"][name])
                for name,value in getattr(alg,key).state_dict().items()))
        optimizer = alg.optimizer.state_dict()
        self.assertEqual(optimizer["param_groups"],source["optimizer_state_dict"]["param_groups"])
        self.assertTrue(all(torch.equal(optimizer["state"][slot][name],value)
            for slot,state in source["optimizer_state_dict"]["state"].items() for name,value in state.items()))
        self.assertEqual(runner.current_learning_iteration,8000)
        self.assertEqual(raw.common_step_counter,192024)


if __name__ == "__main__":
    unittest.main(verbosity=2)
