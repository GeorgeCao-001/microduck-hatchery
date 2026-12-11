"""Construct a standalone core-ONNX robotd policy around the original actor."""

from copy import deepcopy
from dataclasses import dataclass

import numpy as np
import onnx
import onnxruntime as ort
from onnx import AttributeProto, TensorProto, helper, numpy_helper

from .contracts import (
    ADAPTER_SCHEMA, CONTROL_HZ, DELTA_HOME, HISTORY_FRAMES, HOME_ROBOTD, HOME_XGODUCK,
    JOINT_NAMES, MOTION_FRAMES, MOTION_STRIDE, RECOVERY_DURATION_S, ROBOTD_OBS_WIDTH,
    SUPERMIMIC_ACTION_SCALE, TERM_WIDTHS, VELOCITY_CMD_LIMITS,
    MotionClip, inspect_source, robotd_scale, target_limits,
)

REFERENCE_OUTPUTS = ("joint_pos", "joint_vel", "body_quat_w")


@dataclass(frozen=True)
class MotionReference:
    positions: np.ndarray
    velocities: np.ndarray
    quaternions: np.ndarray


def cpu_session(model: onnx.ModelProto) -> ort.InferenceSession:
    options = ort.SessionOptions()
    options.intra_op_num_threads = 1
    options.inter_op_num_threads = 1
    options.log_severity_level = 3
    return ort.InferenceSession(
        model.SerializeToString(), sess_options=options, providers=["CPUExecutionProvider"],
    )


def _assert_inline(tensor):
    if tensor.data_location == TensorProto.EXTERNAL or tensor.external_data:
        raise ValueError(f"external tensor data is unsupported: {tensor.name!r}")


def read_source(path):
    model = onnx.load(path, load_external_data=False)
    if model.functions or model.graph.sparse_initializer:
        raise ValueError("source must use a flat core-ONNX graph with dense initializers")
    for tensor in model.graph.initializer:
        _assert_inline(tensor)
    for node in model.graph.node:
        if node.domain:
            raise ValueError(f"unsupported source operator domain {node.domain!r}")
        if getattr(node, "device_configurations", ()):
            raise ValueError("source node device configurations cannot be embedded in ONNX IR 10")
        for attr in node.attribute:
            if attr.type == AttributeProto.TENSOR:
                _assert_inline(attr.t)
            elif attr.type == AttributeProto.TENSORS:
                for tensor in attr.tensors:
                    _assert_inline(tensor)
            elif attr.type in (AttributeProto.GRAPH, AttributeProto.GRAPHS,
                               AttributeProto.SPARSE_TENSOR, AttributeProto.SPARSE_TENSORS):
                raise ValueError(f"unsupported source graph attribute on {node.op_type!r}")
    return model


def extract_motion_reference(
    model: onnx.ModelProto, session: ort.InferenceSession, clip: MotionClip,
) -> MotionReference:
    # The exporter clamps time_step globally. Check its direct Gather tables to prevent
    # accidentally accepting an out-of-range interval that repeats the last global frame.
    tables = {tensor.name: tensor.dims for tensor in model.graph.initializer}
    for node in model.graph.node:
        if node.op_type == "Gather" and node.output[0] in REFERENCE_OUTPUTS:
            dims = tables.get(node.input[0])
            if dims and clip.end > dims[0]:
                raise ValueError(f"clip end {clip.end} exceeds {node.output[0]} table length {dims[0]}")

    positions = np.empty((clip.frames, 14), dtype=np.float32)
    velocities = np.empty_like(positions)
    quaternions = np.empty((clip.frames, 4), dtype=np.float32)
    obs = np.zeros((1, 388), dtype=np.float32)
    for i, frame in enumerate(range(clip.start, clip.end)):
        q, dq, body = session.run(
            list(REFERENCE_OUTPUTS), {"obs": obs, "time_step": np.array([[frame]], np.float32)},
        )
        positions[i], velocities[i], quaternions[i] = q[0], dq[0], body[0, 0]
    if not all(np.isfinite(values).all() for values in (positions, velocities, quaternions)):
        raise ValueError(f"non-finite motion reference in {clip.action!r}")
    norms = np.linalg.norm(quaternions.astype(np.float64), axis=1, keepdims=True)
    if np.any(norms < 1e-6):
        raise ValueError(f"zero or degenerate trunk quaternion in {clip.action!r}")
    quaternions = (quaternions / norms).astype(np.float32)
    return MotionReference(positions, velocities, quaternions)


class Graph:
    def __init__(self):
        self.nodes = []
        self.initializers = []
        self.constants = {}
        self.serial = 0

    def _name(self, label):
        self.serial += 1
        return f"adapter/{label}_{self.serial}"

    def const(self, value, *, dtype=np.float32, label="constant"):
        data = np.asarray(value, dtype=dtype)
        key = (data.dtype, data.shape, data.tobytes())
        if key not in self.constants:
            name = self._name(label)
            self.initializers.append(numpy_helper.from_array(data, name))
            self.constants[key] = name
        return self.constants[key]

    def indices(self, value):
        return self.const(value, dtype=np.int64, label="indices")

    def op(self, op_type, *inputs, out=None, **attrs):
        name = self._name(op_type)
        output = out if out is not None else name
        self.nodes.append(helper.make_node(op_type, inputs, [output], name=name, **attrs))
        return output

    def block(self, value, start, stop, axis=-1):
        return self.op("Slice", value, self.indices([start]), self.indices([stop]), self.indices([axis]))

    def gather(self, value, indices, axis=-1):
        return self.op("Gather", value, self.indices(indices), axis=axis)

    def reshape(self, value, shape, out=None):
        return self.op("Reshape", value, self.indices(shape), out=out)

    def concat(self, *values):
        return self.op("Concat", *values, axis=-1)

    def clip_vector(self, value, low, high):
        # ONNX Clip takes scalar bounds. Min/Max broadcast per-component limits.
        return self.op("Min", self.op("Max", value, self.const(low)), self.const(high))

    def norm(self, value):
        squares = self.op("Mul", value, value)
        total = self.op("ReduceSum", squares, self.indices([-1]), keepdims=1)
        return self.op("Sqrt", self.op("Add", total, self.const(1e-12)))

    def unit(self, value):
        return self.op("Div", value, self.norm(value))

    def cross(self, a, b):
        return self.op("Sub",
                       self.op("Mul", self.gather(a, [1, 2, 0]), self.gather(b, [2, 0, 1])),
                       self.op("Mul", self.gather(a, [2, 0, 1]), self.gather(b, [1, 2, 0])))

    def quat_multiply(self, a, b):
        aw, av = self.gather(a, [0]), self.block(a, 1, 4)
        bw, bv = self.gather(b, [0]), self.block(b, 1, 4)
        dot = self.op("ReduceSum", self.op("Mul", av, bv), self.indices([-1]), keepdims=1)
        w = self.op("Sub", self.op("Mul", aw, bw), dot)
        v = self.op("Add", self.op("Mul", aw, bv), self.op("Mul", bw, av))
        return self.concat(w, self.op("Add", v, self.cross(av, bv)))

    def embed_actor(self, model, actor_obs):
        needed = {"actions"}
        actor_nodes = []
        for node in reversed(model.graph.node):
            if needed.intersection(node.output):
                actor_nodes.append(node)
                needed.update(name for name in node.input if name)
        inputs = {tensor.name for tensor in model.graph.input}
        if needed & (inputs - {"obs"}):
            raise ValueError(f"actions depends on unsupported actor inputs: {sorted(needed & (inputs - {'obs'}))}")

        def prefix(tensor):
            if tensor == "obs":
                return actor_obs
            return f"source/{tensor}" if tensor else ""

        for tensor in model.graph.initializer:
            if tensor.name in needed:
                copy = deepcopy(tensor)
                copy.name = prefix(tensor.name)
                self.initializers.append(copy)
        for index, node in enumerate(reversed(actor_nodes)):
            copy = deepcopy(node)
            copy.name = f"source/node_{index}/{node.name}"
            copy.input[:] = map(prefix, node.input)
            copy.output[:] = map(prefix, node.output)
            for attr in copy.attribute:
                if attr.type == AttributeProto.TENSOR and attr.t.name:
                    attr.t.name = f"source/{attr.t.name}"
                if attr.type == AttributeProto.TENSORS:
                    for tensor in attr.tensors:
                        if tensor.name:
                            tensor.name = f"source/{tensor.name}"
            self.nodes.append(copy)
        return prefix("actions")


def _history_input(graph, contract, gravity, gyro, position, velocity):
    g = graph
    state = g.reshape("c_in", [1, 480])
    step = g.block(state, 0, 1)
    first = g.op("Less", step, g.const(0.5))
    previous = g.op("Where", first, g.const(np.zeros((1, 14))), g.block(state, 1, 15))
    frame = g.reshape(g.concat(gravity, gyro, position, velocity, previous), [1, 1, 48])
    history = g.reshape("h_in", [1, HISTORY_FRAMES, 48])
    shifted = g.op("Concat", g.block(history, 1, HISTORY_FRAMES, axis=1), frame, axis=1)
    repeated = g.op("Tile", frame, g.indices([1, HISTORY_FRAMES, 1]))
    new_history = g.op("Where", first, repeated, shifted)
    g.reshape(new_history, [1, 1, 480], out="h_out")
    terms = []
    start = 0
    for width in TERM_WIDTHS:
        term = g.block(new_history, start, start + width)
        terms.append(g.reshape(term, [1, HISTORY_FRAMES * width]))
        start += width
    if contract.mode == "velocity":
        low, high = VELOCITY_CMD_LIMITS
        goal = g.clip_vector(g.block("obs", 48, 51), low, high)
    else:
        goal = g.const([[0.0]])
    return g.concat(*terms, goal), step


def _tilt_to_world_down(g, direction):
    """Shortest rotation from a unit gravity vector to world down."""
    x, y, z = (g.gather(direction, [i]) for i in range(3))
    axis_xy = g.concat(g.op("Neg", y), x)
    axis_norm = g.norm(axis_xy)
    # Near +Z, 1-z loses precision. Build the same quaternion from the sine
    # of its half angle and the transverse direction in that hemisphere.
    sine_squared = g.op("Mul", g.op("Add", g.const(1), z), g.const(0.5))
    sine = g.op("Sqrt", g.op("Max", sine_squared, g.const(1e-12)))
    high_w = g.op("Div", axis_norm, g.op("Mul", g.const(2), sine))
    high_xy = g.op("Mul", g.op("Div", axis_xy, axis_norm), sine)
    zero = g.op("Mul", z, g.const(0))
    high_q = g.concat(high_w, high_xy, zero)
    low_q = g.unit(g.concat(g.op("Sub", g.const(1), z), axis_xy, zero))
    q = g.op("Where", g.op("Greater", z, g.const(0)), high_q, low_q)
    inverted = g.op("And", g.op("Greater", z, g.const(0)),
                    g.op("LessOrEqual", axis_norm, g.const(2e-6)))
    return g.unit(g.op("Where", inverted, g.const([0, 1, 0, 0]), q))


def _rot6d(g, q):
    w, x, y, z = (g.gather(q, [i]) for i in range(4))
    two, one = g.const(2), g.const(1)
    w2, x2, y2, z2 = (g.op("Mul", two, component) for component in (w, x, y, z))
    zz = g.op("Mul", z2, z)
    xy = g.op("Mul", x2, y)
    wz = g.op("Mul", w2, z)
    return g.concat(
        g.op("Sub", one, g.op("Add", g.op("Mul", y2, y), zz)),
        g.op("Sub", xy, wz),
        g.op("Add", xy, wz),
        g.op("Sub", one, g.op("Add", g.op("Mul", x2, x), zz)),
        g.op("Sub", g.op("Mul", x2, z), g.op("Mul", w2, y)),
        g.op("Add", g.op("Mul", y2, z), g.op("Mul", w2, x)),
    )


def _heading(g, q):
    matrix = _rot6d(g, q)
    forward = g.gather(matrix, [0, 2])
    lateral_heading = g.op("Mul", g.gather(matrix, [3, 1]), g.const([1, -1]))
    return g.unit(g.op("Where", g.op("Greater", g.norm(forward), g.const(1e-4)),
                       forward, lateral_heading))


def _initial_orientation(g, gravity, reference):
    tilt = _tilt_to_world_down(g, gravity)
    tilt_heading = _heading(g, tilt)
    tx, ty = g.gather(tilt_heading, [0]), g.gather(tilt_heading, [1])
    heading = _heading(g, reference)
    rx, ry = g.gather(heading, [0]), g.gather(heading, [1])
    cosine = g.op("Clip", g.op("Add", g.op("Mul", tx, rx), g.op("Mul", ty, ry)), g.const(-1), g.const(1))
    sine = g.op("Sub", g.op("Mul", tx, ry), g.op("Mul", ty, rx))
    # Use the larger half-angle component directly to avoid cancellation near 0 and pi.
    abs_cos = g.op("Abs", cosine)
    large = g.op("Sqrt", g.op("Mul", g.op("Add", g.const(1), abs_cos), g.const(0.5)))
    small = g.op("Div", sine, g.op("Mul", g.const(2), large))
    near_zero = g.op("GreaterOrEqual", cosine, g.const(0))
    q_w = g.op("Where", near_zero, large, g.op("Abs", small))
    q_z = g.op("Where", near_zero, small,
               g.op("Where", g.op("Less", sine, g.const(0)), g.op("Neg", large), large))
    yaw = g.concat(q_w, g.const([[0, 0]]), q_z)
    return g.unit(g.quat_multiply(yaw, tilt))


def _track_orientation(g, previous, gyro, gravity, g_norm):
    increment = g.concat(g.const([[1.0]]), g.op("Mul", gyro, g.const(0.5 / CONTROL_HZ)))
    prediction = g.unit(g.quat_multiply(previous, increment))
    predicted_conj = g.op("Mul", prediction, g.const([1, -1, -1, -1]))
    pure_g = g.concat(g.const([[0.0]]), gravity)
    world_g = g.quat_multiply(g.quat_multiply(prediction, pure_g), predicted_conj)
    correction = _tilt_to_world_down(g, g.unit(g.block(world_g, 1, 4)))
    # Blend the world-frame tilt correction with identity. Its axis is horizontal,
    # so the correction contributes no world yaw rate.
    blend = g.unit(g.op("Add", g.const([[0.92, 0, 0, 0]]), g.op("Mul", g.const(0.08), correction)))
    corrected = g.unit(g.quat_multiply(blend, prediction))
    return g.op("Where", g.op("Greater", g_norm, g.const(0.2)), corrected, prediction)


def _motion_input(g, clip, reference, gravity, gyro, position, velocity):
    frame_qdq = np.concatenate((reference.positions, reference.velocities), axis=1)
    future = np.minimum(
        np.arange(clip.frames)[:, None] + MOTION_STRIDE * np.arange(MOTION_FRAMES), clip.frames - 1,
    )
    cmd_table = g.const(frame_qdq[future].reshape(clip.frames, -1), label="clip_joint_window")
    quat_table = g.const(reference.quaternions[future], label="clip_quat_window")

    state = g.reshape("h_in", [1, 32])
    step = g.block(state, 0, 1)
    previous_q = g.block(state, 15, 19)
    first = g.op("Less", step, g.const(0.5))
    if clip.frames == 1:
        # Its saturated cursor remains zero. The tracked quaternion distinguishes reset from frame 0.
        first = g.op("And", first, g.op("Less", g.norm(previous_q), g.const(0.5)))
    previous_a = g.op("Where", first, g.const(np.zeros((1, 14))), g.block(state, 1, 15))
    frame = g.op("Cast", g.op("Clip", step, g.const(0), g.const(clip.frames - 1)),
                 to=TensorProto.INT64)
    frame = g.reshape(frame, [1])
    command = g.op("Gather", cmd_table, frame, axis=0)
    future_q = g.op("Gather", quat_table, frame, axis=0)

    g_norm = g.norm(gravity)
    g_unit = g.op("Where", g.op("Greater", g_norm, g.const(1e-4)),
                  g.op("Div", gravity, g_norm), g.const([[0, 0, -1]]))
    initial = _initial_orientation(g, g_unit, g.const(reference.quaternions[:1]))
    tracked = _track_orientation(g, previous_q, gyro, g_unit, g_norm)
    current = g.op("Where", first, initial, tracked)
    conjugate = g.op("Mul", current, g.const([1, -1, -1, -1]))
    relative = g.quat_multiply(g.reshape(conjugate, [1, 1, 4]), future_q)
    orientation = g.reshape(_rot6d(g, relative), [1, MOTION_FRAMES * 6])
    obs = g.concat(gravity, gyro, position, velocity, previous_a, command, orientation)
    return obs, step, current


def build_adapter(
    source: onnx.ModelProto, *, clip: MotionClip | None = None,
    reference: MotionReference | None = None, action_scale: float = 1.0,
    clamp_to_hd1910: bool = False,
) -> onnx.ModelProto:
    contract = inspect_source(source)
    action_scale = robotd_scale(action_scale)
    motion = contract.mode == "motion"
    if motion and (clip is None or reference is None):
        raise ValueError("motion requires a reference clip")
    if not motion and (clip is not None or reference is not None):
        raise ValueError("reference clips apply only to motion")

    g = Graph()
    gyro = g.block("obs", 0, 3)
    gravity = g.block("obs", 3, 6)
    position = g.op("Add", g.block("obs", 6, 20), g.const(DELTA_HOME))
    velocity = g.block("obs", 20, 34)
    if motion:
        actor_obs, step, orientation = _motion_input(g, clip, reference, gravity, gyro, position, velocity)
    else:
        actor_obs, step = _history_input(g, contract, gravity, gyro, position, velocity)
    action = g.embed_actor(source, actor_obs)
    next_step = g.op("Add", step, g.const(1))
    if motion:
        next_step = g.op("Min", next_step, g.const(clip.frames - 1))
        state = g.concat(next_step, action, orientation, g.const(np.zeros((1, 13))))
        g.reshape(state, [1, 1, 32], out="h_out")
        g.op("Identity", g.const(np.zeros((1, 1, 32))), out="c_out")
    else:
        state = g.concat(next_step, action, g.const(np.zeros((1, 465))))
        g.reshape(state, [1, 1, 480], out="c_out")

    low, high = target_limits(clamp_to_hd1910)
    unbounded = g.op("Add", g.const(HOME_XGODUCK), g.op("Mul", g.const(SUPERMIMIC_ACTION_SCALE), action))
    target = g.clip_vector(unbounded, low, high)
    offset = g.op("Sub", target, g.const(HOME_ROBOTD))
    g.op("Div", offset, g.const(action_scale), out="actions")

    size = contract.state_size
    inputs = [helper.make_tensor_value_info(name, TensorProto.FLOAT, shape) for name, shape in (
        ("obs", [1, ROBOTD_OBS_WIDTH]), ("h_in", [1, 1, size]), ("c_in", [1, 1, size]),
    )]
    outputs = [helper.make_tensor_value_info(name, TensorProto.FLOAT, shape) for name, shape in (
        ("actions", [1, 14]), ("h_out", [1, 1, size]), ("c_out", [1, 1, size]),
    )]
    model = helper.make_model(
        helper.make_graph(g.nodes, "SuperMimic robotd stateful adapter", inputs, outputs, g.initializers),
        producer_name="supermimic-adapter", opset_imports=[helper.make_opsetid("", contract.opset)],
        ir_version=min(source.ir_version, 10),
    )
    duration = clip.frames / CONTROL_HZ if motion else (
        RECOVERY_DURATION_S if contract.mode == "recovery" else 0.0
    )
    helper.set_model_props(model, {
        "adapter_schema": ADAPTER_SCHEMA, "source_mode": contract.mode,
        "source_action": clip.action if motion else contract.mode,
        "source_variant": clip.variant if motion else "",
        "clip_frames": str(clip.frames if motion else 0),
        "recommended_duration_s": str(duration), "robotd_action_scale": str(action_scale),
        "required_robotd_lowpass": "1.0", "joint_names": ",".join(JOINT_NAMES),
        "clamp_to_hd1910_limits": "true" if clamp_to_hd1910 else "false",
    })
    onnx.checker.check_model(model, full_check=True)
    return model
