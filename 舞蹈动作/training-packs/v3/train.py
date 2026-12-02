"""Train a MuJoCo residual policy from a recorded dance."""
import argparse
from pathlib import Path

import gymnasium as gym
import numpy as np

from trajectory import CLIPS, Plant, Reference


class DanceTracking(gym.Env):
    def __init__(self,clip,profile="position",random_start=True):
        self.r=Reference(clip,profile)
        self.plant=Plant(profile)
        self.random_start=random_start
        self.i=0
        self.end=len(self.r.time)-1
        self.jp=self.r.arrays["qpos_joint_adr"]
        self.jv=self.r.arrays["qvel_joint_adr"]
        self.ranges=self.plant.model.jnt_range[self.plant.model.actuator_trnid[:,0]]
        self.scale=np.full(15,.055)
        self.scale[-1]=.06
        self.action_space=gym.spaces.Box(-1.,1.,(15,),dtype=np.float32)
        self.plant.restore(self.r)
        self.observation_space=gym.spaces.Box(-np.inf,np.inf,self.observe().shape,dtype=np.float32)

    def observe(self):
        d,r,i=self.plant.data,self.r,self.i
        return np.concatenate((d.qpos[:3]-r.qpos[i,:3],d.qpos[3:7],d.qvel[:6],
            d.qpos[self.jp]-r.qpos[i,self.jp],d.qvel[self.jv],r.qpos[i,3:7],r.qpos[i,self.jp],
            r.qvel[i,self.jv],r.controls[i],r.arrays["command13"][i],
            r.arrays["foot_contact"][i],[i/self.end,r.arrays["stage_id"][i]/len(r.arrays["stage_names"])]
        )).astype(np.float32)

    def reset(self,*,seed=None,options=None):
        super().reset(seed=seed)
        self.i=int(self.np_random.integers(0,self.end)) if self.random_start else 0
        self.plant.restore(self.r,self.i)
        return self.observe(),{"frame":self.i}

    def step(self, action):
        r,p=self.r,self.plant
        goal=np.clip(r.controls[self.i]+self.scale*np.clip(action,-1.,1.),*self.ranges.T)
        p.step(goal)
        self.i+=1
        i,d=self.i,p.data
        q,v=r.qpos[i],r.qvel[i]
        pos_err=np.sum((d.qpos[:3]-q[:3])**2)
        joint_err=np.mean((d.qpos[self.jp]-q[self.jp])**2)
        joint_vel_err=np.mean((d.qvel[self.jv]-v[self.jv])**2)
        angle=2*np.arccos(min(1.,abs(d.qpos[3:7]@q[3:7])))
        feet,other=p.contacts()
        contact_match=np.mean(feet==r.arrays["foot_contact"][i])
        jaw_err=(d.qpos[self.jp[-1]]-q[self.jp[-1]])**2
        reward=(.34*np.exp(-joint_err/.15**2)+.14*np.exp(-joint_vel_err/2.5**2)+
                .17*np.exp(-pos_err/.055**2)+.17*np.exp(-(angle/.28)**2)+
                .10*contact_match+.08*np.exp(-jaw_err/.09**2)-.012*np.mean(action**2))
        return self.observe(),float(reward),bool(other or d.qpos[2]<.070),i>=self.end,{
            "frame":i,"stage_id":int(r.arrays["stage_id"][i]),"root_error_m":float(np.sqrt(pos_err))
        }


if __name__=="__main__":
    from stable_baselines3 import PPO
    from torch import set_num_threads

    parser=argparse.ArgumentParser()
    parser.add_argument("clip",choices=CLIPS)
    parser.add_argument("--profile",choices=("position","hd"),default="position")
    parser.add_argument("--steps",type=int,default=100000)
    parser.add_argument("--out",type=Path,default=Path("checkpoints"))
    args=parser.parse_args()
    set_num_threads(1)
    env=DanceTracking(args.clip,args.profile)
    model=PPO("MlpPolicy",env,n_steps=256,batch_size=64,n_epochs=4,learning_rate=1e-4,
              policy_kwargs={"log_std_init":-3.},seed=0,device="cpu",verbose=1)
    model.learn(total_timesteps=args.steps)
    args.out.mkdir(parents=True,exist_ok=True)
    model.save(args.out/f"{args.clip}_{args.profile}_ppo")
    env.close()
