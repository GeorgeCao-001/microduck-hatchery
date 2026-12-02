"""Replay actual controls with mj_step. Optional viewer on the same rollout."""
import argparse
from contextlib import nullcontext
import time

import mujoco as mj
import numpy as np

from trajectory import CLIPS, GroundContacts, Reference, load_model


def replay(clip, viewer=False):
    model = load_model()
    data = mj.MjData(model)
    ref = Reference(clip)
    ref.restore(model, data)
    contacts = GroundContacts(model)
    nstep = round(1 / ref.fps / model.opt.timestep)
    if viewer:
        from mujoco.viewer import launch_passive
        window = launch_passive(model, data)
    else:
        window = nullcontext()
    root = model.body("trunk_base").id
    max_xy_error = 0.
    max_joint_error = 0.
    any_nonfoot = False
    max_tilt = 0.
    frames = 0
    qp = model.jnt_qposadr[model.actuator_trnid[:,0]]
    with window as handle:
        if handle:
            handle.cam.distance = .63
            handle.cam.elevation = -16
            handle.cam.azimuth = 132
        for k, u in enumerate(ref.controls[:-1]):
            if handle and not handle.is_running():
                break
            started = time.perf_counter()
            data.ctrl[:] = u
            mj.mj_step(model, data, nstep=nstep)
            mj.mj_forward(model, data)
            frames += 1
            q_err = data.qpos - ref.qpos[k + 1]
            max_xy_error = max(max_xy_error, np.linalg.norm(q_err[:2]))
            max_joint_error = max(max_joint_error, np.max(np.abs(q_err[qp])))
            _, other = contacts.read(data)
            any_nonfoot |= other
            max_tilt = max(max_tilt, np.rad2deg(np.arccos(np.clip(data.xmat[root, 8], -1., 1.))))
            if handle:
                handle.cam.lookat[:] = data.qpos[:3] + [0., 0., .025]
                handle.sync()
                time.sleep(max(0., 1/ref.fps - (time.perf_counter()-started)))
    summary = dict(frames=frames, max_root_xy_error_m=float(max_xy_error),
                   max_joint_error_rad=float(max_joint_error),
                   max_tilt_deg=float(max_tilt), nonfoot_ground_contact=bool(any_nonfoot))
    print(f"{clip}: {summary}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("clip", choices=(*CLIPS, "all"))
    parser.add_argument("--viewer", action="store_true")
    args = parser.parse_args()
    for name in CLIPS if args.clip == "all" else (args.clip,):
        replay(name, args.viewer)
