# SPDX-License-Identifier: Apache-2.0
"""Upstream MicroDuck dual-teacher BC, attached to the official PPO update.

Reference algorithm provenance is retained in the existing source archive.
Local changes: local-only frozen teachers, contract checks and BC checkpoint I/O.
The PPO loss, rollout, return calculation and optimizer remain upstream.
"""

import copy
from dataclasses import dataclass, field
import hashlib
import math
from pathlib import Path

import torch
from rsl_rl.algorithms import PPO
from .symmetry import PpoWithSymmetryCfg


@dataclass
class PpoWithTeachersCfg(PpoWithSymmetryCfg):
    bc_cfg: dict | None = field(default=None)
    class_name: str = "mjlab_microduck.tasks.teacher_guidance.PpoWithTeachers"


def teacher_identities(cfg):
    result = {}
    for role, key in (("recovery", "checkpoint_path"), ("walk", "anchor_checkpoint_path")):
        path = Path(cfg[key]).resolve(strict=True)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        expected = cfg.get(role + "_sha256")
        if expected and expected != digest:
            raise ValueError(f"The confirmed {role} teacher changed: {path}")
        result[role] = {"path": str(path), "sha256": digest}
    return result


def frozen_actor(actor, path, device):
    loaded = torch.load(path, map_location=device, weights_only=False)
    teacher = copy.deepcopy(actor)
    teacher.load_state_dict(loaded["actor_state_dict"], strict=True)
    teacher.eval()
    teacher.requires_grad_(False)
    return teacher


def tilted(flat, section, angle):
    gravity = flat[:, section[0]:section[1]]
    gravity = gravity / gravity.norm(dim=1, keepdim=True).clamp_min(1e-6)
    return -gravity[:, 2] < math.cos(math.radians(angle))


class PpoWithTeachers(PPO):
    """Reference fallen/upright BC partition; native PPO and native state loading."""

    def __init__(self, actor, critic, storage, *args, bc_cfg=None, **kwargs):
        super().__init__(actor, critic, storage, *args, **kwargs)
        self.bc_cfg = copy.deepcopy(bc_cfg)
        self.expert = self.anchor = self.bc_optimizer = None
        self.teacher_ids = None
        if bc_cfg:
            self.teacher_ids = teacher_identities(bc_cfg)
            self.expert = frozen_actor(actor, self.teacher_ids["recovery"]["path"], self.device)
            self.anchor = frozen_actor(actor, self.teacher_ids["walk"]["path"], self.device)
            self.bc_optimizer = torch.optim.Adam(actor.parameters(), lr=bc_cfg["learning_rate"])
            print("[teachers] Frozen recovery and walking actors loaded with their own normalizers")

    def _bc_update(self):
        cfg = self.bc_cfg
        obs = self.storage.observations.flatten(0, 1)
        groups = list(self.actor.obs_groups)
        flat = torch.cat([obs[group] for group in groups], dim=-1)
        fallen = tilted(flat, cfg["gravity_slice"], cfg["gate_tilt_deg"])
        upright = ~tilted(flat, cfg["gravity_slice"], cfg["anchor_tilt_deg"])
        stats = {"teacher_recovery_fraction": fallen.float().mean().item(),
                 "teacher_walk_fraction": upright.float().mean().item()}
        if fallen.sum().item() < cfg["min_samples"]:
            fallen = torch.zeros_like(fallen)
        indices = (fallen | upright).nonzero().flatten()
        if not indices.numel():
            return {**stats, "teacher_bc": 0.}
        obs, fallen = obs[indices], fallen[indices]
        weight = torch.where(fallen, cfg["coef"], cfg["anchor_coef"])
        with torch.no_grad():
            targets = torch.zeros(len(indices), self.storage.actions.shape[-1], device=self.device)
            if fallen.any():
                inputs = obs[fallen].clone()
                flattened = torch.cat([inputs[group] for group in groups], dim=-1).clone()
                left, right = cfg["twist_slice"]
                flattened[:, left:right] = 0.
                offset = 0
                for group in groups:
                    width = inputs[group].shape[-1]
                    inputs[group] = flattened[:, offset:offset + width]
                    offset += width
                targets[fallen] = self.expert(inputs, stochastic_output=False)
            if (~fallen).any():
                targets[~fallen] = self.anchor(obs[~fallen], stochastic_output=False)
        size = max(cfg["min_mini_batch"], len(indices) // cfg["mini_batches"])
        total, steps = 0., 0
        for _ in range(cfg["epochs"]):
            permutation = torch.randperm(len(indices), device=self.device)
            for start in range(0, len(indices), size):
                selection = permutation[start:start + size]
                predicted = self.actor(obs[selection], stochastic_output=False)
                loss = (weight[selection] * (predicted - targets[selection]).square().mean(dim=1)).mean()
                self.bc_optimizer.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self.actor.parameters(), self.max_grad_norm)
                self.bc_optimizer.step()
                total += loss.item()
                steps += 1
        return {**stats, "teacher_bc": total / max(1, steps)}

    def update(self):
        losses = super().update()
        if self.expert is not None:
            losses.update(self._bc_update())
        return losses

    def save(self):
        saved = super().save()
        if self.bc_optimizer is not None:
            saved["joint_teachers"] = {"revision": 1, "teachers": self.teacher_ids,
                                       "bc_optimizer": self.bc_optimizer.state_dict(),
                                       "ppo_learning_rate": self.learning_rate}
        return saved

    def load(self, loaded_dict, load_cfg=None, strict=True):
        full_optimizer = load_cfg is None or load_cfg.get("optimizer", False)
        metadata = loaded_dict.get("joint_teachers")
        if full_optimizer and self.bc_optimizer is not None:
            if not metadata or metadata.get("revision") != 1 or metadata.get("teachers") != self.teacher_ids:
                raise ValueError("Full mixed-task resume requires the same confirmed teachers and BC state")
        result = super().load(loaded_dict, load_cfg, strict)
        if full_optimizer and self.bc_optimizer is not None:
            self.bc_optimizer.load_state_dict(metadata["bc_optimizer"])
            self.learning_rate = metadata["ppo_learning_rate"]
            for group in self.optimizer.param_groups:
                group["lr"] = self.learning_rate
        return result
