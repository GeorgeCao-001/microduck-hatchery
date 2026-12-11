"""Compare the compiled graph against raw ORT inference and an independent NumPy rollout."""

from time import perf_counter_ns

import numpy as np
import onnx

from .contracts import (
    ADAPTER_SCHEMA, CONTROL_HZ, HD1910_PHYSICAL_LIMITS, HOME_ROBOTD, HOME_XGODUCK,
    JOINT_NAMES, MAX_STATE, MOTION_FRAMES, MOTION_STRIDE, RECOVERY_DURATION_S, SOFT_JOINT_LIMITS_09,
    SUPERMIMIC_ACTION_SCALE, VELOCITY_CMD_LIMITS, inspect_source, metadata,
    require_metadata, require_shape, robotd_scale, target_limits,
)
from .graph_builder import cpu_session, extract_motion_reference

ACTIONS = ["actions", "h_out", "c_out"]
DOWN = np.array([0.0, 0.0, -1.0])


def _skew(v):
    x, y, z = v
    return np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])


def _axis_rotation(axis, angle):
    cross = _skew(axis)
    return np.eye(3) + np.sin(angle) * cross + (1 - np.cos(angle)) * (cross @ cross)


def quaternion_matrix(quaternion):
    """Body-to-world matrix from a WXYZ quaternion."""
    q = np.asarray(quaternion, dtype=np.float64)
    w, *v = q / np.linalg.norm(q)
    v = np.asarray(v)
    return (1 - 2 * (v @ v)) * np.eye(3) + 2 * np.outer(v, v) + 2 * w * _skew(v)


def _heading(matrix):
    x, y = matrix[:2, 0]
    if np.hypot(x, y) <= 1e-4:
        y, x = -matrix[0, 1], matrix[1, 1]
    return np.arctan2(y, x)


def _tilt_error(gravity):
    axis = np.cross(gravity, DOWN)
    magnitude = np.linalg.norm(axis)
    if magnitude <= 1.75e-6:
        return np.array([1.0, 0.0, 0.0]), np.pi if gravity[2] > 0 else 0.0
    return axis / magnitude, np.arctan2(magnitude, gravity @ DOWN)


def _reference_pose(previous, gyro, gravity, reference_start):
    magnitude = np.linalg.norm(gravity)
    unit = gravity / magnitude if magnitude > 1e-4 else DOWN
    if previous is None:
        tilt = _axis_rotation(*_tilt_error(unit))
        yaw = _heading(reference_start) - _heading(tilt)
        return _axis_rotation(-DOWN, yaw) @ tilt
    rate = np.linalg.norm(gyro)
    prediction = previous
    if rate > 0:
        prediction = previous @ _axis_rotation(gyro / rate, 2 * np.arctan(rate / (2 * CONTROL_HZ)))
    if magnitude <= 0.2:
        return prediction
    axis, error = _tilt_error(prediction @ unit)
    # Equivalent angle of the normalized blend, expressed as a rotation matrix.
    correction = 2 * np.arctan2(0.08 * np.sin(error / 2), 0.92 + 0.08 * np.cos(error / 2))
    return _axis_rotation(axis, correction) @ prediction


def rotation_error(actual, expected):
    difference = np.linalg.norm(actual - expected)
    return float(2 * np.arcsin(np.clip(difference / (2 * np.sqrt(2)), 0.0, 1.0)))


def _check_adapted(model, source, clip):
    props = metadata(model)
    require_metadata(props, "adapter_schema", ADAPTER_SCHEMA)
    require_metadata(props, "source_mode", source.mode)
    require_metadata(props, "joint_names", JOINT_NAMES)
    require_metadata(props, "required_robotd_lowpass", "1.0")
    require_metadata(props, "source_action", clip.action if clip else source.mode)
    require_metadata(props, "source_variant", clip.variant if clip else "")
    require_metadata(props, "clip_frames", str(clip.frames if clip else 0))
    duration = clip.frames / CONTROL_HZ if clip else (
        RECOVERY_DURATION_S if source.mode == "recovery" else 0.0
    )
    if float(props["recommended_duration_s"]) != duration:
        raise ValueError(f"adapted recommended_duration_s must be {duration}")
    if model.ir_version > 10 or [(o.domain, o.version) for o in model.opset_import] != [("", source.opset)]:
        raise ValueError("adapted ONNX must preserve the source core opset with IR <= 10")
    inputs = {tensor.name: tensor for tensor in model.graph.input}
    outputs = {tensor.name: tensor for tensor in model.graph.output}
    if set(inputs) != {"obs", "h_in", "c_in"} or set(outputs) != set(ACTIONS):
        raise ValueError("adapted ONNX must offer only the robotd recurrent inputs and outputs")
    if not 1 <= source.state_size <= MAX_STATE:
        raise ValueError(f"robotd state size {source.state_size} is out of bounds")
    require_shape(inputs, "obs", (1, 61))
    require_shape(outputs, "actions", (1, 14))
    for tensors, names in ((inputs, ("h_in", "c_in")), (outputs, ("h_out", "c_out"))):
        for name in names:
            require_shape(tensors, name, (1, 1, source.state_size))
    clamp = props.get("clamp_to_hd1910_limits")
    if clamp not in ("true", "false"):
        raise ValueError("adapted clamp_to_hd1910_limits must be true or false")
    return robotd_scale(float(props["robotd_action_scale"])), clamp == "true"


def _obs(tick, pose=None, rate=None):
    obs = np.zeros((1, 61), dtype=np.float32)
    obs[0, 0:3] = rate if rate is not None else (0.23, -0.18, np.sin(tick * 0.08))
    obs[0, 3:6] = pose.T @ DOWN if pose is not None else (0.12, 0.34, -0.93)
    indices = np.arange(14)
    obs[0, 6:20] = 0.35 * np.sin(0.13 * tick + 0.31 * indices)
    obs[0, 20:34] = 1.2 * np.cos(0.11 * tick + 0.53 * indices)
    obs[0, 34:48] = 5000 + tick + indices
    obs[0, 48:51] = (np.sin(tick * 0.07), 0.5 * np.cos(tick * 0.06), 1.8 * np.sin(tick * 0.05))
    obs[0, 51:] = -900
    return obs


def _limit_summary(values, bounds):
    low, high = bounds
    excess = np.maximum(low - values, values - high)
    j_max = np.maximum(0.0, excess.max(axis=0))
    return {
        "exceeded": bool(np.any(j_max > 1e-6)),
        "max_excess_rad": float(j_max.max()),
        "joints": {name: float(amount) for name, amount in zip(JOINT_NAMES, j_max) if amount > 1e-6},
    }


def limit_report(values):
    return {
        "training_soft_0.9": _limit_summary(values, SOFT_JOINT_LIMITS_09),
        "hd1910_physical": _limit_summary(values, HD1910_PHYSICAL_LIMITS.T),
    }


def _verify_trace(adapted, raw, source, clip, reference, scale, bounds, ticks, trace_name):
    motion = clip is not None
    max_target_error = max_state_error = max_pose_error = max_known_error = 0.0
    zero = np.zeros((1, 1, source.state_size), dtype=np.float32)
    hidden, cell = zero, zero
    track = history = None
    previous = np.zeros(14)
    early = []
    latencies, targets, unbounded, measured = [], [], [], []
    if motion:
        reference_matrices = np.stack([quaternion_matrix(q) for q in reference.quaternions])
        start = reference_matrices[0]
        start_pose = _axis_rotation(-DOWN, _heading(start)) @ _axis_rotation([0, 1, 0], 0.21)
        axis = np.array([0.85, -0.48, 0.21])
        axis /= np.linalg.norm(axis)
        rate = 3.1 * axis if trace_name == "synthetic_roll" else np.zeros(3)
    else:
        start = None

    for tick in range(ticks):
        if motion:
            angle = tick * np.linalg.norm(rate) / CONTROL_HZ
            true_pose = start_pose @ _axis_rotation(axis, angle)
            obs = _obs(tick, true_pose, rate)
        else:
            obs = _obs(tick)
        gyro, gravity = obs[0, :3], obs[0, 3:6]
        q_abs = obs[0, 6:20] + HOME_ROBOTD
        q_relative, dq = q_abs - HOME_XGODUCK, obs[0, 20:34]
        proprio = np.concatenate((gravity, gyro, q_relative, dq, previous))
        if motion:
            track = _reference_pose(track, gyro.astype(np.float64), gravity.astype(np.float64), start)
            index = min(tick, clip.frames - 1)
            at = np.array([min(index + MOTION_STRIDE * i, clip.frames - 1) for i in range(MOTION_FRAMES)])
            ref_goals = np.column_stack((reference.positions[at], reference.velocities[at]))
            relative = (track.T @ reference_matrices[at])[:, :, :2]
            raw_obs = np.concatenate((proprio, ref_goals.ravel(), relative.ravel()))
            raw_inputs = {"time_step": np.array([[clip.start + index]], dtype=np.float32)}
        else:
            history = np.tile(proprio, (10, 1)) if tick == 0 else np.vstack((history[1:], proprio))
            term_major = np.concatenate([history[:, span].ravel() for span in (
                slice(0, 3), slice(3, 6), slice(6, 20), slice(20, 34), slice(34, 48),
            )])
            goal = np.clip(obs[0, 48:51], *VELOCITY_CMD_LIMITS) if source.mode == "velocity" else [0.0]
            raw_obs, raw_inputs = np.concatenate((term_major, goal)), {}
        raw_inputs["obs"] = raw_obs.astype(np.float32)[None, :]
        previous = raw.run(["actions"], raw_inputs)[0][0].astype(np.float64)
        if not np.isfinite(previous).all():
            raise ValueError(f"{trace_name}: non-finite source actions at tick {tick}")
        before_clip = HOME_XGODUCK + SUPERMIMIC_ACTION_SCALE * previous
        expected = np.clip(before_clip, *bounds)
        feed = {"obs": obs, "h_in": hidden, "c_in": cell}
        start_ns = perf_counter_ns()
        outputs = adapted.run(ACTIONS, feed)
        latencies.append((perf_counter_ns() - start_ns) / 1e6)
        if not all(np.isfinite(output).all() for output in outputs):
            raise ValueError(f"{trace_name}: non-finite output at tick {tick}")
        # Compare an identical recurrent state with the robotd previous-action slot cleared.
        isolated = obs.copy()
        isolated[:, 34:48] = 0
        other = adapted.run(ACTIONS, {**feed, "obs": isolated})
        if not all(np.array_equal(left, right) for left, right in zip(outputs, other)):
            raise ValueError(f"{trace_name}: adapter consumed obs[:,34:48] at tick {tick}")
        if tick < 5:
            early.append((obs, outputs))
        action, hidden, cell = outputs
        actual_target = HOME_ROBOTD + scale * action[0].astype(np.float64)
        max_target_error = max(max_target_error, np.max(np.abs(expected - actual_target)))
        targets.append(actual_target)
        unbounded.append(before_clip)
        measured.append(q_abs)
        if motion:
            h = hidden.ravel()
            expected_t = min(tick + 1, clip.frames - 1)
            if h[0] != expected_t or np.any(h[19:]) or np.any(cell):
                raise ValueError(f"{trace_name}: invalid motion cursor or padding at tick {tick}")
            max_state_error = max(max_state_error, np.max(np.abs(h[1:15] - previous)))
            q = h[15:19]
            if abs(np.linalg.norm(q) - 1.0) > 1e-5:
                raise ValueError(f"{trace_name}: tracked quaternion is not unit length at tick {tick}")
            current_pose = quaternion_matrix(q)
            max_pose_error = max(max_pose_error, rotation_error(current_pose, track))
            max_known_error = max(max_known_error, rotation_error(current_pose, true_pose))
        else:
            expected_cell = np.r_[tick + 1, previous, np.zeros(465)]
            max_state_error = max(
                max_state_error, np.max(np.abs(hidden.ravel() - history.ravel())),
                np.max(np.abs(cell.ravel() - expected_cell)),
            )

    hidden, cell = zero, zero
    reset_match = True
    for obs, expected in early:
        outputs = adapted.run(ACTIONS, {"obs": obs, "h_in": hidden, "c_in": cell})
        reset_match &= all(np.array_equal(left, right) for left, right in zip(outputs, expected))
        _, hidden, cell = outputs
    return {
        "steps": ticks,
        "max_target_error_rad": float(max_target_error),
        "max_state_error": float(max_state_error),
        "max_quaternion_reference_error_rad": max_pose_error if motion else None,
        "max_quaternion_tracking_error_rad": max_known_error if motion else None,
        "reset_exact_match": reset_match,
    }, latencies, {
        "adapted_targets": np.stack(targets), "raw_targets_before_clip": np.stack(unbounded),
        "input_trajectory": np.stack(measured),
    }


def verify_models(adapted: onnx.ModelProto, raw: onnx.ModelProto, *, clip=None, steps=200):
    if steps < 1:
        raise ValueError("verification requires at least one step")
    source = inspect_source(raw)
    if (clip is not None) != (source.mode == "motion"):
        raise ValueError("verification requires a clip exactly when the source is motion")
    scale, clamp = _check_adapted(adapted, source, clip)
    onnx.checker.check_model(adapted, full_check=True)
    adapted_session, raw_session = cpu_session(adapted), cpu_session(raw)
    reference = extract_motion_reference(raw, raw_session, clip) if clip else None
    zero_state = np.zeros((1, 1, source.state_size), dtype=np.float32)
    warmup = {"obs": np.zeros((1, 61), np.float32), "h_in": zero_state, "c_in": zero_state}
    warmup_finite = all(np.isfinite(output).all() for output in adapted_session.run(ACTIONS, warmup))
    warmup["obs"][0, 5] = 1.0
    inverted_finite = all(np.isfinite(output).all() for output in adapted_session.run(ACTIONS, warmup))
    traces, latencies, values = {}, [], {}
    names = ("known_constant", "synthetic_roll") if clip else ("closed_loop",)
    ticks = max(steps, clip.frames + 10) if clip else steps
    for name in names:
        trace, millis, series = _verify_trace(
            adapted_session, raw_session, source, clip, reference, scale, target_limits(clamp), ticks, name,
        )
        traces[name] = trace
        latencies.extend(millis)
        for key, array in series.items():
            values.setdefault(key, []).append(array)
    limits = {key: limit_report(np.concatenate(series)) for key, series in values.items()}
    if reference is not None:
        limits["clip_reference_joint_pos"] = limit_report(reference.positions)
    max_error = max(trace["max_target_error_rad"] for trace in traces.values())
    p99 = float(np.percentile(latencies, 99))
    reset_match = all(trace["reset_exact_match"] for trace in traces.values())
    observed_limits = limits["adapted_targets"]
    ok = (
        warmup_finite and inverted_finite and reset_match
        and max_error < (1e-4 if clip else 1e-5) and p99 < 20
        and all(trace["max_state_error"] < (3e-4 if clip else 3e-5) for trace in traces.values())
        and not observed_limits["training_soft_0.9"]["exceeded"]
        and (not clamp or not observed_limits["hd1910_physical"]["exceeded"])
    )
    if clip:
        ok = ok and all(
            trace["max_quaternion_reference_error_rad"] < 1e-4
            and trace["max_quaternion_tracking_error_rad"] < 0.01
            for trace in traces.values()
        )
    return {
        "status": "VERIFY_OK" if ok else "VERIFY_FAILED",
        "source_mode": source.mode, "source_action": clip.action if clip else source.mode,
        "clip_frames": clip.frames if clip else 0, "state_size": source.state_size,
        "max_target_error_rad": max_error, "warmup_finite": warmup_finite,
        "inverted_finite": inverted_finite, "reset_exact_match": reset_match,
        "cpu_p99_ms": p99, "robotd_action_scale": scale, "clamp_to_hd1910_limits": clamp,
        "limits": limits, "traces": traces,
    }
