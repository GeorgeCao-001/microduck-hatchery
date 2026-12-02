"""Gymnasium motion tracking with a 15-channel position-target residual."""
import argparse
from pathlib import Path

import gymnasium as gym
import mujoco as mj
import numpy as np

from trajectory import CLIPS, GroundContacts, Reference, load_model


class MicroDuckDanceEnv(gym.Env):
    def __init__(self, clip="zigzag", random_start=True):
        self.ref = Reference(clip)
        self.model = load_model()
        self.data = mj.MjData(self.model)
        self.random_start = random_start
        self.nstep = round(1 / self.ref.fps / self.model.opt.timestep)
        self.end = len(self.ref.time) - 1
        self.trunk = self.model.body("trunk_base").id
        self.contact_reader = GroundContacts(self.model)
        joint_ids = self.model.actuator_trnid[:, 0]
        self.jp = self.model.jnt_qposadr[joint_ids]
        self.jv = self.model.jnt_dofadr[joint_ids]
        self.residual_rad = np.full(self.model.nu, .06)
        self.residual_rad[self.model.actuator("jaw").id] = .08
        self.action_space = gym.spaces.Box(-1., 1., (self.model.nu,), dtype=np.float32)
        self.i = 0
        self.ref.restore(self.model, self.data)
        self.observation_space = gym.spaces.Box(
            -np.inf, np.inf, self._observation().shape, dtype=np.float32)

    def _observation(self):
        d, r, k = self.data, self.ref, self.i
        p = r.qpos[k]
        phase = 2*np.pi*r.time[k]/r.period
        return np.concatenate((
            d.qpos[:3]-p[:3], d.qpos[3:7], d.qvel[:6],
            d.qpos[self.jp], d.qvel[self.jv], p[3:7], p[self.jp], r.qvel[k,self.jv],
            r.controls[k], r.arrays["command13"][k],
            [np.sin(phase), np.cos(phase), k/self.end],
        )).astype(np.float32)

    def reset(self, *, seed=None, options=None):
        super().reset(seed=seed)
        first_cycle = round(self.ref.period * self.ref.fps)
        self.i = int(self.np_random.integers(0, first_cycle)) if self.random_start else 0
        self.ref.restore(self.model, self.data, self.i)
        return self._observation(), {"frame": self.i}

    def step(self, action):
        d, m, r = self.data, self.model, self.ref
        u = r.controls[self.i] + self.residual_rad*np.clip(action, -1., 1.)
        d.ctrl[:] = np.clip(u, m.actuator_ctrlrange[:,0], m.actuator_ctrlrange[:,1])
        mj.mj_step(m, d, nstep=self.nstep)
        mj.mj_forward(m, d)
        self.i += 1
        p, v = r.qpos[self.i], r.qvel[self.i]
        joint_mse = np.mean(np.square(d.qpos[self.jp] - p[self.jp]))
        vel_mse = np.mean(np.square(d.qvel[self.jv] - v[self.jv]))
        root_mse = np.sum(np.square(d.qpos[:3] - p[:3]))
        alignment = min(1., abs(float(d.qpos[3:7] @ p[3:7])))
        angle = 2*np.arccos(alignment)
        feet, other = self.contact_reader.read(d)
        contact_match = np.mean(feet == r.arrays["foot_contact"][self.i])
        jaw_error = d.qpos[self.jp[-1]] - p[self.jp[-1]]
        reward = (.32*np.exp(-joint_mse/.12**2) +
                  .10*np.exp(-vel_mse/2.0**2) +
                  .21*np.exp(-root_mse/.055**2) +
                  .17*np.exp(-(angle/.26)**2) +
                  .08*contact_match +
                  .12*np.exp(-(jaw_error/.10)**2) -
                  .012*np.mean(np.square(action)))
        fallen = d.qpos[2] < .075 or d.xmat[self.trunk, 8] < .63
        terminated = bool(fallen or other)
        return self._observation(), float(reward), terminated, self.i >= self.end, {
            "frame": self.i, "root_error_m": float(np.sqrt(root_mse)), "body_error_rad": float(angle)
        }


if __name__ == "__main__":
    from stable_baselines3 import PPO
    from torch import set_num_threads

    parser = argparse.ArgumentParser()
    parser.add_argument("clip", choices=CLIPS)
    parser.add_argument("--steps", type=int, default=100_000)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path, default=Path("checkpoints"))
    args = parser.parse_args()
    set_num_threads(1)
    env = MicroDuckDanceEnv(args.clip)
    model = PPO("MlpPolicy", env, n_steps=256, batch_size=64, learning_rate=1e-4,
                n_epochs=4, seed=args.seed, device="cpu", verbose=1,
                policy_kwargs={"log_std_init": -3.})
    model.learn(total_timesteps=args.steps)
    args.out.mkdir(parents=True, exist_ok=True)
    model.save(args.out / f"{args.clip}_ppo")
    env.close()
