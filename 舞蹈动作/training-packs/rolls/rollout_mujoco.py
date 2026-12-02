"""Replay the recorded rolls or train 50 Hz residual tracking on the V3 plant."""
import argparse
from contextlib import nullcontext
from pathlib import Path
import sys
import time

import mujoco as mj
import numpy as np

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'v3_plant'))
from trajectory import Plant, STATE

CLIPS = ('forward_position', 'forward_hd', 'backward_position', 'backward_hd')


def load_clip(name):
    direction = name.split('_', 1)[0]
    path = ROOT.parents[1] / 'actions' / f'{direction}_roll' / f'{name}.npz'
    with np.load(path) as source:
        return dict(source)


def reset(p, clip):
    if p.driver:
        p.model.dof_damping[:] = clip['dof_damping'][0]
        p.model.dof_frictionloss[:] = clip['dof_frictionloss'][0]
    mj.mj_setState(p.model, p.data, clip['integration_state'][0], STATE)
    mj.mj_forward(p.model, p.data)
    if p.driver:
        p.driver.reset()
        p.driver.last_ts = p.data.time - p.model.opt.timestep


def advance(p, goal):
    if p.driver:
        p.driver.q_target[:] = goal[:14]
        p.data.ctrl[p.jaw] = goal[14]
        p.driver.update()
    else:
        p.data.ctrl[:] = goal
    mj.mj_step(p.model, p.data)
    mj.mj_forward(p.model, p.data)


def replay(name, viewer=False):
    clip = load_clip(name)
    p = Plant(str(clip['profile']))
    reset(p, clip)
    window = nullcontext()
    if viewer:
        from mujoco.viewer import launch_passive
        window = launch_passive(p.model, p.data)
    errors = np.zeros(2)
    count = 0
    with window as handle:
        for i, goal in enumerate(clip['ctrl_target_rad'][:-1]):
            if handle and not handle.is_running():
                break
            tick = time.perf_counter()
            advance(p, goal)
            count += 1
            errors = np.maximum(errors, (np.max(np.abs(p.data.qpos-clip['qpos'][i+1])),
                                         np.max(np.abs(p.data.qvel-clip['qvel'][i+1]))))
            if handle:
                handle.cam.lookat[:] = [p.data.qpos[0], p.data.qpos[1], .12]
                handle.cam.azimuth = 90
                handle.cam.distance = .75
                handle.cam.elevation = -12
                if i % 4 == 0:
                    handle.sync()
                time.sleep(max(0, p.model.opt.timestep-(time.perf_counter()-tick)))
    return dict(intervals=count, max_qpos_error=float(errors[0]), max_qvel_error=float(errors[1]),
                final_double_support=bool(p.contacts()[0].all()))


def make_training_env(name):
    import gymnasium as gym

    class RollTracking(gym.Env):
        def __init__(self):
            self.ref = load_clip(name)
            self.p = Plant(str(self.ref['profile']))
            m = self.p.model
            ids = m.actuator_trnid[:, 0]
            self.q = m.jnt_qposadr[ids]
            self.limits = m.jnt_range[ids]
            self.v = m.jnt_dofadr[ids]
            self.action_space = gym.spaces.Box(-1., 1., (m.nu,), dtype=np.float32)
            obs, _ = self.reset()
            self.observation_space = gym.spaces.Box(-np.inf, np.inf, obs.shape, dtype=np.float32)

        def observe(self):
            d, r, k = self.p.data, self.ref, self.k
            return np.r_[d.qpos[:3]-r['qpos'][k,:3], d.qpos[3:7], d.qvel[:6],
                         d.qpos[self.q]-r['qpos'][k,self.q], d.qvel[self.v],
                         r['qpos'][k,3:7], r['qpos'][k,self.q], r['qvel'][k,self.v],
                         r['ctrl_target_rad'][k], r['contact'][k], k/(len(r['qpos'])-1)].astype(np.float32)

        def reset(self, *, seed=None, options=None):
            super().reset(seed=seed)
            self.k = 0
            reset(self.p, self.ref)
            return self.observe(), {}

        def step(self, action):
            r, p, d = self.ref, self.p, self.p.data
            trim = .05*np.clip(action, -1., 1.)
            end = min(self.k + p.frames, len(r['qpos'])-1)
            for k in range(self.k, end):
                advance(p, np.clip(r['ctrl_target_rad'][k]+trim, *self.limits.T))
            self.k = end
            ref = r['qpos'][end]
            pos = np.linalg.norm(d.qpos[:3]-ref[:3])
            angle = 2*np.arccos(np.clip(abs(d.qpos[3:7] @ ref[3:7]), 0., 1.))
            joint = np.mean((d.qpos[self.q]-ref[self.q])**2)
            speed = np.mean((d.qvel[self.v]-r['qvel'][end,self.v])**2)
            feet, body = p.contacts()
            contact_score = np.mean(np.r_[feet == r['contact'][end,:2], body == r['contact'][end,2:].any()])
            reward = (.23*np.exp(-(pos/.07)**2) + .27*np.exp(-(angle/.32)**2)
                      + .28*np.exp(-joint/.18**2) + .12*np.exp(-speed/3.**2)
                      + .10*contact_score - .012*np.mean(action**2))
            return self.observe(), float(reward), False, end == len(r['qpos'])-1, {'base_error_m': pos}

    return RollTracking()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('clip', choices=(*CLIPS, 'all'))
    parser.add_argument('--viewer', action='store_true')
    parser.add_argument('--train-steps', type=int, default=0)
    parser.add_argument('--out', type=Path, default=ROOT/'checkpoints')
    args = parser.parse_args()
    for clip in CLIPS if args.clip == 'all' else (args.clip,):
        if args.train_steps:
            from stable_baselines3 import PPO
            from torch import set_num_threads
            set_num_threads(1)
            env = make_training_env(clip)
            model = PPO('MlpPolicy', env, n_steps=256, batch_size=64, n_epochs=4,
                        learning_rate=1e-4, policy_kwargs={'log_std_init': -3.},
                        seed=0, device='cpu', verbose=1)
            model.learn(total_timesteps=args.train_steps)
            args.out.mkdir(parents=True, exist_ok=True)
            model.save(args.out / f'{clip}_ppo')
            env.close()
        else:
            print(clip, replay(clip, args.viewer), flush=True)
