"""50 Hz training references and their two MuJoCo plants."""
from pathlib import Path

import mujoco as mj
import numpy as np

ROOT=Path(__file__).resolve().parent
ACTION_ROOT = ROOT.parents[1] / 'actions'
ACTION_BY_CLIP = {
    'ballet_switch': 'ballet_switch',
    'box_pop': 'box_pop',
    'glitch_xl': 'glitch',
    'kick_rewind': 'kick_rewind',
    'kick_turn_xl': 'kick_turn',
    'laugh_xl': 'laugh',
    'left_stand_kick': 'left_stand_kick',
    'open_edge_01': 'open_edge_01',
    'open_edge_21': 'open_edge_21',
    'open_electric': 'open_electric',
    'orbit_rewind': 'orbit_rewind',
    'rebound_xl': 'rebound',
    'spin_540': 'spin',
    'turn_xl': 'turn',
    'wave_slalom': 'wave_slalom',
    'zigzag_xl': 'zigzag',
}

XML=ROOT/"model/microduck_dance.xml"
STATE=mj.mjtState.mjSTATE_INTEGRATION
CLIPS=("open_electric","open_edge_21","open_edge_01","zigzag_xl","laugh_xl","spin_540",
       "kick_turn_xl","rebound_xl","glitch_xl","turn_xl","box_pop","orbit_rewind",
       "kick_rewind","ballet_switch","wave_slalom","left_stand_kick")


class Reference:
    def __init__(self, clip, profile="position"):
        with np.load(ACTION_ROOT / ACTION_BY_CLIP[clip] / "v3" / profile / f"{clip}.npz") as data:
            self.arrays=dict(data)
        self.fps=int(self.arrays["fps"])
        self.time=self.arrays["time_s"]
        self.period=float(self.time[-1])
        self.controls=self.arrays["ctrl_target_rad"]
        self.qpos=self.arrays["qpos"]
        self.qvel=self.arrays["qvel"]

    def sample(self,t):
        i=int(np.clip(np.rint(t*self.fps),0,len(self.time)-1))
        keys=("qpos","qvel","ctrl_target_rad","joint_pos_rad","joint_vel_rad_s","foot_contact",
              "foot_site_xyz_m","root_xyz_m","root_quat_wxyz","head_nose_down_rad","jaw_open_rad",
              "stage_id","phase","motor_trim_rad","command13")
        return {k:self.arrays[k][i] for k in keys}


class Plant:
    def __init__(self, profile="position"):
        self.driver=None
        if profile=="position":
            self.model=mj.MjModel.from_xml_path(str(XML))
            self.data=mj.MjData(self.model)
        else:
            self.model,self.data,self.driver=self._hd()
        self.frames=round(.02/self.model.opt.timestep)
        self.floor=self.model.geom("floor").id
        self.feet=[self.model.geom(f"{s}_foot_collision").id for s in ("left","right")]
        self.jaw=self.model.actuator("jaw").id

    @staticmethod
    def _hd():
        from bam.model import load_model
        from bam.mujoco import MujocoController

        params=load_model(str(ROOT/"model/feetech_hd1910_7_4v_m6.json"))
        params.actuator.kp=5.
        params.actuator.vin=7.4
        params.actuator.max_current=2.
        spec=mj.MjSpec.from_file(str(XML))
        names=[]
        for act in spec.actuators:
            if act.name=="jaw":
                continue
            names.append(act.name)
            act.set_to_motor()
            act.ctrllimited=0
            act.forcelimited=1
            act.forcerange=[-1.5,1.5]
            joint=spec.joint(act.name)
            joint.damping=np.zeros((3,1))
            joint.frictionloss=0.
            joint.solref_friction=[-5e4,-2e2]
            joint.solimp_friction=[.99,.9999,.001,.5,2.]
        m=spec.compile()
        d=mj.MjData(m)
        return m,d,MujocoController(params,names,m,d)

    def restore(self,reference,index=0):
        m,d=self.model,self.data
        if self.driver:
            m.dof_damping[:]=reference.arrays["dof_damping"][index]
            m.dof_frictionloss[:]=reference.arrays["dof_frictionloss"][index]
        mj.mj_setState(m,d,reference.arrays["integration_state"][index],STATE)
        mj.mj_forward(m,d)
        if self.driver:
            self.driver.reset()
            self.driver.last_ts=d.time-m.opt.timestep

    def step(self,goal):
        m,d=self.model,self.data
        if self.driver:
            self.driver.q_target[:]=goal[:14]
            d.ctrl[self.jaw]=goal[self.jaw]
            for _ in range(self.frames):
                self.driver.update()
                mj.mj_step(m,d)
        else:
            d.ctrl[:]=goal
            mj.mj_step(m,d,nstep=self.frames)
        mj.mj_forward(m,d)

    def contacts(self):
        feet=np.zeros(2,dtype=bool)
        other=False
        for c in self.data.contact:
            a,b=c.geom
            if self.floor in (a,b):
                g=b if a==self.floor else a
                if g in self.feet:
                    feet[self.feet.index(g)]=True
                else:
                    other=True
        return feet,other
