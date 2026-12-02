"""Replay the full 50 Hz controls on the selected actuator model."""
import argparse
from contextlib import nullcontext
import time

import numpy as np

from trajectory import CLIPS, Plant, Reference


def replay(clip, profile, viewer=False):
    r=Reference(clip,profile)
    p=Plant(profile)
    p.restore(r)
    if viewer:
        from mujoco.viewer import launch_passive
        context=launch_passive(p.model,p.data)
    else:
        context=nullcontext()
    err=np.zeros(2)
    contacts=0
    count=0
    with context as handle:
        if handle:
            handle.cam.distance=.75
            handle.cam.elevation=-20
            handle.cam.azimuth=135
        for i,u in enumerate(r.controls[:-1]):
            if handle and not handle.is_running():
                break
            t=time.perf_counter()
            p.step(u)
            count+=1
            delta=p.data.qpos-r.qpos[i+1]
            err=np.maximum(err,[np.linalg.norm(delta[:2]),abs(delta[7:]).max()])
            contacts+=p.contacts()[1]
            if handle:
                handle.cam.lookat[:]=p.data.qpos[:3]+[0,0,.025]
                handle.sync()
                time.sleep(max(0,1./r.fps-(time.perf_counter()-t)))
    return dict(frames=count,root_xy_error_m=float(err[0]),joint_error_rad=float(err[1]),
                nonfoot_contact_frames=int(contacts),two_feet_end=bool(p.contacts()[0].all()))


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("clip",choices=(*CLIPS,"all"))
    parser.add_argument("--profile",choices=("position","hd"),default="position")
    parser.add_argument("--viewer",action="store_true")
    a=parser.parse_args()
    for n in CLIPS if a.clip=="all" else [a.clip]:
        print(n,replay(n,a.profile,a.viewer))
