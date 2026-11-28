"""Build collision-clear XgoDuck teacher starts using CPU forward kinematics."""

import hashlib
import json
import math
import re
from pathlib import Path

import mujoco
import numpy as np

# Load mjlab's task discovery before importing robot constants (avoids its
# auto-discovery observing a partially imported constants module).
import mjlab.tasks
from mjlab_microduck.robot.xgoduck_constants import (
    XGODUCK_HOME_FRAME, XGODUCK_ALLCOLLISIONS_XML, get_standup_spec,
)
from mjlab_microduck.tasks.microduck_standup_env_cfg import SITTING_JOINT_OVERRIDES


def main():
    model = get_standup_spec().compile()
    data = mujoco.MjData(model)
    rng = np.random.default_rng(42)
    home = model.qpos0.copy()
    servo = []
    for j in range(1, model.njnt):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
        if name.startswith("passive_"):
            continue
        servo.append(j)
        for pattern, value in XGODUCK_HOME_FRAME.joint_pos.items():
            if re.fullmatch(pattern, name):
                home[model.jnt_qposadr[j]] = value
    assert len(servo) == 14
    geoms = []
    for gid in range(model.ngeom):
        name = mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_GEOM, gid) or ""
        if not name.endswith("_collision"):
            continue
        assert model.geom_type[gid] == mujoco.mjtGeom.mjGEOM_MESH
        mid = model.geom_dataid[gid]
        start, count = model.mesh_vertadr[mid], model.mesh_vertnum[mid]
        geoms.append((gid, model.mesh_vert[start:start+count].copy()))
    assert geoms

    def pose(kind, angle=0.0, sample=0):
        q = home.copy()
        q[:3] = 0
        q[3:7] = (1, 0, 0, 0)
        if kind == "sitting":
            for index, value in SITTING_JOINT_OVERRIDES.items():
                q[model.jnt_qposadr[servo[index]]] = value
        # Small joint variation, always constrained by the actual joint limits.
        for j in servo:
            adr = model.jnt_qposadr[j]
            value = q[adr] + (rng.uniform(-0.04, 0.04) if sample else 0)
            q[adr] = np.clip(value, *model.jnt_range[j])
        if kind in ("standing", "sitting"):
            pitch, roll = rng.uniform(-0.06, 0.06, 2) if sample else (0, 0)
            cp, sp = math.cos(pitch/2), math.sin(pitch/2)
            cr, sr = math.cos(roll/2), math.sin(roll/2)
            q[3:7] = (cr*cp, sr*cp, cr*sp, -sr*sp)
        else:
            s = 2**-.5
            if kind == "front":
                q[3:7] = (s, 0, s, 0)
            else:
                # Supine, then rotation around body z (the horizontal spine).
                theta = math.radians(angle)
                ct, st = math.cos(theta/2), math.sin(theta/2)
                q[3:7] = (s*ct, -s*st, -s*ct, s*st)
        data.qpos[:] = q
        mujoco.mj_forward(model, data)
        lowest = min(float((v @ data.geom_xmat[g].reshape(3, 3)[2] +
                            data.geom_xpos[g, 2]).min()) for g, v in geoms)
        q[2] = 0.002 - lowest
        return q.tolist()

    groups = {}
    for kind in ("standing", "sitting", "front"):
        groups[kind] = [pose(kind, sample=i) for i in range(96)]
    for angle in range(-90, 91, 5):
        groups[f"back_{angle}"] = [pose("back", angle, i) for i in range(24)]
    content = {
        "schema_version": 1, "seed": 42, "clearance_m": 0.002,
        "method": "CPU mj_forward, lowest named collision-mesh vertex + clearance; no settling",
        "xml_sha256": hashlib.sha256(XGODUCK_ALLCOLLISIONS_XML.read_bytes()).hexdigest(),
        "joint_names": [mujoco.mj_id2name(model, mujoco.mjtObj.mjOBJ_JOINT, j)
                        for j in range(1, model.njnt)],
        "groups": groups,
    }
    destination = Path(__file__).resolve().parents[1] / "src/mjlab_microduck/robot/xgoduck/recovery_reset_catalog.json"
    destination.write_text(json.dumps(content, separators=(",", ":")) + "\n")
    print(json.dumps({"catalog": str(destination), "groups": len(groups),
                      "poses": sum(map(len, groups.values())), "clearance_m": .002}))


if __name__ == "__main__":
    main()
