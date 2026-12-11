"""Source export contracts and the robotd joint space."""

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnx

JOINT_NAMES = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)
HOME_ROBOTD = np.array([
    0.0, -0.0873, -0.4579, -0.0049, 0.4530, 0.3491, 0.3491,
    0.0, 0.0, 0.0, 0.0873, 0.4579, 0.0049, -0.4530,
], dtype=np.float64)
HOME_XGODUCK = np.array([
    0.0, -0.0873, -0.41887902047863906, -0.0049, 0.41887902047863906,
    0.3491, 0.3491, 0.0, 0.0, 0.0, 0.0873, 0.41887902047863906,
    0.0049, -0.41887902047863906,
], dtype=np.float64)
DELTA_HOME = HOME_ROBOTD - HOME_XGODUCK
SUPERMIMIC_ACTION_SCALE = 0.35
SOFT_JOINT_LIMITS_09 = np.array([
    [-0.1865, -0.3455751918948772, -1.413716694115407, -1.413716694115407,
     -1.413716694115407, -2.1860248893640423, -1.6493361431346414,
     -2.670353755551324, -0.39269908169872414, -0.4165, -0.3455751918948772,
     -1.413716694115407, -1.413716694115407, -1.413716694115407],
    [0.4165, 0.3455751918948772, 1.413716694115407, 1.413716694115407,
     1.413716694115407, 0.8770279476926232, 1.6493361431346414,
     2.670353755551324, 0.39269908169872414, 0.1865, 0.3455751918948772,
     1.413716694115407, 1.413716694115407, 1.413716694115407],
], dtype=np.float64)
HD1910_PHYSICAL_LIMITS = np.array([
    (-0.43633231, 0.52359878), (-0.38397244, 0.38397244), (-1.57079633, 1.57079633),
    (-1.57079633, 1.57079633), (-1.22173048, 1.22173048), (-1.57079633, 1.22173048),
    (-1.57079633, 1.57079633), (-2.96705973, 2.96705973), (-0.34906585, 0.34906585),
    (-0.52359878, 0.43633231), (-0.38397244, 0.38397244), (-1.57079633, 1.57079633),
    (-1.57079633, 1.57079633), (-1.22173048, 1.22173048),
], dtype=np.float64)
VELOCITY_CMD_LIMITS = np.array([[-0.40, -0.30, -1.0], [0.40, 0.30, 1.0]])

ADAPTER_SCHEMA = "supermimic-robotd-stateful/v1"
ROBOTD_OBS_WIDTH = 61
TERM_WIDTHS = (3, 3, 14, 14, 14)
HISTORY_FRAMES = 10
MOTION_FRAMES = 10
MOTION_STRIDE = 5
CONTROL_HZ = 50
RECOVERY_DURATION_S = 2.0
MAX_STATE = 1_048_576
PROPRIO = ("projected_gravity", "base_ang_vel", "joint_pos", "joint_vel", "actions")
MOTION_DEPLOY = "sensor_proprio_then_motion_goal_without_privileged_anchor_position"
VELOCITY_TASKS = ("velocity", "velocity-corridor", "walk-forward", "walk-backward",
                  "walk-side", "walk-turn")


@dataclass(frozen=True)
class SourceContract:
    mode: str
    width: int
    state_size: int
    opset: int


@dataclass(frozen=True)
class MotionClip:
    action: str
    variant: str
    start: int
    end: int

    @property
    def frames(self) -> int:
        return self.end - self.start


def metadata(model: onnx.ModelProto) -> dict[str, str]:
    result = {}
    for prop in model.metadata_props:
        if prop.key in result:
            raise ValueError(f"duplicate ONNX metadata key {prop.key!r}")
        result[prop.key] = prop.value
    return result


def csv_values(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(","))


def require_metadata(props, key, expected):
    value = props.get(key)
    actual = csv_values(value) if isinstance(expected, tuple) and value is not None else value
    if actual != expected:
        raise ValueError(f"metadata {key}: expected {expected!r}, got {value!r}")


def tensor_shape(value: onnx.ValueInfoProto) -> tuple[int, ...]:
    tensor = value.type.tensor_type
    if tensor.elem_type != onnx.TensorProto.FLOAT or not tensor.HasField("shape"):
        raise ValueError(f"tensor {value.name!r}: expected a float32 tensor with static shape")
    if any(not dim.HasField("dim_value") or dim.dim_value <= 0 for dim in tensor.shape.dim):
        raise ValueError(f"tensor {value.name!r}: expected positive static dimensions")
    return tuple(dim.dim_value for dim in tensor.shape.dim)


def require_shape(tensors, name, expected):
    if name not in tensors:
        raise ValueError(f"missing ONNX tensor {name!r}")
    actual = tensor_shape(tensors[name])
    if actual != expected:
        raise ValueError(f"tensor {name!r}: expected {expected}, got {actual}")


def inspect_source(model: onnx.ModelProto) -> SourceContract:
    opsets = [(entry.domain, entry.version) for entry in model.opset_import]
    if opsets not in [[("", 17)], [("", 18)]]:
        raise ValueError(f"expected core ONNX opset 17 or 18, got {opsets}")
    inputs = {tensor.name: tensor for tensor in model.graph.input}
    outputs = {tensor.name: tensor for tensor in model.graph.output}
    if "obs" not in inputs:
        raise ValueError("missing source ONNX input 'obs'")
    shape = tensor_shape(inputs["obs"])
    modes = {(1, 483): "velocity", (1, 481): "recovery", (1, 388): "motion"}
    if shape not in modes:
        raise ValueError(f"tensor 'obs': expected [1,483], [1,481] or [1,388], got {shape}")
    mode = modes[shape]
    props = metadata(model)
    require_metadata(props, "joint_names", JOINT_NAMES)
    terms = (*PROPRIO, "command")
    histories = (10, 10, 10, 10, 10, 1)
    expected_inputs = {"obs"}
    require_shape(outputs, "actions", (1, 14))
    if mode == "motion":
        terms = (*terms, "motion_anchor_ori_b")
        histories = (1,) * len(terms)
        require_metadata(props, "deploy_contract", MOTION_DEPLOY)
        if "command_names" in props:
            require_metadata(props, "command_names", ("motion",))
        if "command_task" in props:
            require_metadata(props, "command_task", "motion")
        if "command_fields" in props:
            require_metadata(props, "command_fields", ("joint_pos", "joint_vel"))
        expected_inputs.add("time_step")
        require_shape(inputs, "time_step", (1, 1))
        require_shape(outputs, "joint_pos", (1, 14))
        require_shape(outputs, "joint_vel", (1, 14))
        if "body_quat_w" not in outputs:
            raise ValueError("missing ONNX tensor 'body_quat_w'")
        quat_shape = tensor_shape(outputs["body_quat_w"])
        if len(quat_shape) != 3 or quat_shape[0] != 1 or quat_shape[-1] != 4:
            raise ValueError(f"tensor 'body_quat_w': expected [1,bodies,4], got {quat_shape}")
        if "anchor_body_name" in props:
            require_metadata(props, "anchor_body_name", "trunk_base")
        if "body_names" in props:
            names = csv_values(props["body_names"])
            if names[0] != "trunk_base" or len(names) != quat_shape[1]:
                raise ValueError("metadata body_names: body_quat_w must list trunk_base first")
    else:
        if mode == "velocity":
            if props.get("command_task") not in VELOCITY_TASKS:
                raise ValueError(f"metadata command_task: expected a velocity task, "
                                 f"got {props.get('command_task')!r}")
            require_metadata(props, "command_fields", ("vx_body", "vy_body", "yaw_rate_body"))
        else:
            require_metadata(props, "command_task", "recovery")
            require_metadata(props, "command_fields", ("stand_zero",))
        if props.get("deploy_contract") == MOTION_DEPLOY:
            raise ValueError(f"metadata deploy_contract: motion conflicts with {mode} obs shape")
        if set(outputs) != {"actions"}:
            raise ValueError(f"{mode} source must expose only 'actions', got {sorted(outputs)}")
    if set(inputs) != expected_inputs:
        raise ValueError(f"{mode} source inputs: expected {sorted(expected_inputs)}, got {sorted(inputs)}")
    require_metadata(props, "observation_names", terms)
    raw_history = props.get("observation_history_lengths", "")
    try:
        actual_history = tuple(float(x) for x in csv_values(raw_history))
    except ValueError:
        actual_history = ()
    if actual_history != histories:
        raise ValueError(f"metadata observation_history_lengths: expected {histories}, got {raw_history!r}")
    if "action_scale" in props:
        try:
            scale_matches = np.isclose(float(props["action_scale"]), SUPERMIMIC_ACTION_SCALE,
                                       rtol=0, atol=1e-7)
        except ValueError:
            scale_matches = False
        if not scale_matches:
            raise ValueError(f"metadata action_scale: expected 0.35, got {props['action_scale']!r}")
    return SourceContract(mode, shape[-1], 32 if mode == "motion" else 480, opsets[0][1])


def select_clip(path: Path, action: str, variant: str | None) -> MotionClip:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if (data["format"] != "xgoduck-supermimic-motion-actions" or data["version"] != 1
                or data["fps"] != CONTROL_HZ):
            raise ValueError("expected xgoduck-supermimic-motion-actions v1 at 50 Hz")
        group = data["actions"][action]
        if group["command_interface"] != "motion":
            raise ValueError(f"{action!r} does not declare the motion command interface")
        if variant is None:
            candidates = [row for row in group["trajectories"]
                          if row["clip_id"] == group["default_clip_id"]]
        else:
            candidates = [row for row in group["trajectories"] if row["variant"] == variant]
        if len(candidates) != 1:
            raise ValueError(f"{action!r}: expected one matching clip for variant {variant!r}")
        row, = candidates
        start, end = row["start"], row["end"]
        if (type(start) is not int or type(end) is not int or not 0 <= start < end <= 2**24
                or not isinstance(row["variant"], str) or not row["variant"]):
            raise ValueError(f"{action!r}: invalid clip interval or variant in {row!r}")
    except (KeyError, TypeError) as error:
        raise ValueError(f"{path}: invalid motion actions or unknown selection: {error}") from error
    return MotionClip(action, row["variant"], start, end)


def clip_for_mode(contract, path, action, variant):
    if contract.mode == "motion":
        if path is None or not action:
            raise ValueError("motion requires both --actions-json and --action")
        return select_clip(path, action, variant)
    if path is not None or action is not None or variant is not None:
        raise ValueError("--actions-json, --action and --variant apply only to motion")
    return None


def target_limits(clamp_to_hd1910: bool) -> np.ndarray:
    return np.stack([
        np.maximum(SOFT_JOINT_LIMITS_09[0], HD1910_PHYSICAL_LIMITS[:, 0]),
        np.minimum(SOFT_JOINT_LIMITS_09[1], HD1910_PHYSICAL_LIMITS[:, 1]),
    ]) if clamp_to_hd1910 else SOFT_JOINT_LIMITS_09


def robotd_scale(value: float) -> float:
    # Reject scales whose reciprocal or float32 encoding is unusable in the graph.
    if not np.isfinite(value) or not np.finfo(np.float32).tiny <= value <= np.finfo(np.float32).max:
        raise ValueError("robotd action scale must be a positive normal float32")
    return value
