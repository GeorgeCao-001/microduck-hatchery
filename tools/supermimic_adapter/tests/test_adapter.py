import json

import numpy as np
import onnx
import pytest
from onnx import TensorProto, helper, numpy_helper

from supermimic_adapter.cli import main
from supermimic_adapter.contracts import (
    HOME_ROBOTD, HD1910_PHYSICAL_LIMITS, JOINT_NAMES, MOTION_DEPLOY, PROPRIO,
    MotionClip, inspect_source,
)
from supermimic_adapter.graph_builder import build_adapter, cpu_session, extract_motion_reference
from supermimic_adapter.verify import ACTIONS, quaternion_matrix, rotation_error, verify_models


def _tensor(name, values):
    return numpy_helper.from_array(np.asarray(values), name)


def _value(name, shape):
    return helper.make_tensor_value_info(name, TensorProto.FLOAT, shape)


def source_model(mode, *, opset=18, actor_weights=None, bias=None):
    widths = {"velocity": 483, "recovery": 481, "motion": 388}
    width = widths[mode]
    inputs, outputs = [_value("obs", [1, width])], [_value("actions", [1, 14])]
    rng = np.random.default_rng(29)
    if actor_weights is None:
        # Weight every position differently so permuted terms, frames, or quaternion
        # components change the output. Keep the raw-action feedback comfortably stable.
        actor_weights = rng.normal(0, 0.017, (width, 14)).astype(np.float32)
    bias = np.arange(14, dtype=np.float32) * 0.035 if bias is None else bias
    initializers = [_tensor("weight", actor_weights), _tensor("bias", bias)]
    nodes = [helper.make_node("Gemm", ["obs", "weight", "bias"], ["actions"], name="actor")]
    terms = (*PROPRIO, "command")
    history = [10] * 5 + [1]
    props = {"joint_names": ",".join(JOINT_NAMES), "action_scale": "0.35"}
    if mode == "motion":
        inputs.append(_value("time_step", [1, 1]))
        initializers.append(_tensor("axis", np.array([-1], dtype=np.int64)))
        nodes.extend([
            helper.make_node("Cast", ["time_step"], ["index_2d"], to=TensorProto.INT64),
            helper.make_node("Squeeze", ["index_2d", "axis"], ["index"]),
        ])
        frames = np.arange(60, dtype=np.float32)
        joint = np.arange(14, dtype=np.float32)
        position = 0.07 * np.sin(0.17 * frames[:, None] + joint / 5)
        velocity = 0.32 * np.cos(0.24 * frames[:, None] + joint / 3)
        yaw = 0.52 + frames * 0.02
        quaternion = np.zeros((len(frames), 2, 4), np.float32)
        quaternion[:, 0, 0], quaternion[:, 0, 3] = np.cos(yaw / 2), np.sin(yaw / 2)
        quaternion[:, 1, 2] = 1.0
        for name, array in (("joint_pos", position), ("joint_vel", velocity),
                            ("body_quat_w", quaternion)):
            table = "table_" + name
            nodes.append(helper.make_node("Gather", [table, "index"], [name], axis=0))
            outputs.append(_value(name, [1, *array.shape[1:]]))
            initializers.append(_tensor(table, array))
        terms = (*terms, "motion_anchor_ori_b")
        history = [1] * len(terms)
        props.update(deploy_contract=MOTION_DEPLOY, command_names="motion",
                     anchor_body_name="trunk_base", body_names="trunk_base,neck_pitch")
    else:
        fields = "vx_body,vy_body,yaw_rate_body" if mode == "velocity" else "stand_zero"
        props.update(command_task="velocity-corridor" if mode == "velocity" else mode,
                     command_fields=fields)
    props.update(observation_names=",".join(terms),
                 observation_history_lengths=",".join(f"{n:.3f}" for n in history))
    model = helper.make_model(helper.make_graph(nodes, mode, inputs, outputs, initializers),
                              opset_imports=[helper.make_opsetid("", opset)], ir_version=8)
    helper.set_model_props(model, props)
    return model


def _static_contract(model, size, opset):
    assert model.ir_version <= 10
    assert [(entry.domain, entry.version) for entry in model.opset_import] == [("", opset)]
    session = cpu_session(model)
    expected_inputs = [("obs", [1, 61]), ("h_in", [1, 1, size]), ("c_in", [1, 1, size])]
    expected_outputs = [("actions", [1, 14]), ("h_out", [1, 1, size]), ("c_out", [1, 1, size])]
    assert [(t.name, t.shape) for t in session.get_inputs()] == expected_inputs
    assert [(t.name, t.shape) for t in session.get_outputs()] == expected_outputs
    assert all(t.type == "tensor(float)" for t in session.get_inputs() + session.get_outputs())
    assert not any(t.external_data for t in model.graph.initializer)
    return session


def _inputs(size):
    return {"obs": np.zeros((1, 61), np.float32),
            "h_in": np.zeros((1, 1, size), np.float32), "c_in": np.zeros((1, 1, size), np.float32)}


def _metrics(raw, adapted, report):
    print(json.dumps({
        "mode": report["source_mode"], "raw_bytes": raw.ByteSize(), "adapted_bytes": adapted.ByteSize(),
        **{key: report[key] for key in (
            "max_target_error_rad", "warmup_finite", "reset_exact_match", "cpu_p99_ms", "traces",
        )},
    }))


@pytest.mark.parametrize(("mode", "opset"), [("velocity", 17), ("recovery", 18)])
def test_history_closed_loop(mode, opset):
    raw = source_model(mode, opset=opset)
    adapted = build_adapter(raw)
    _static_contract(adapted, 480, opset)
    report = verify_models(adapted, raw)
    _metrics(raw, adapted, report)
    assert report["status"] == "VERIFY_OK", report
    assert report["max_target_error_rad"] < 1e-5


def test_velocity_first_frame_sliding_window_clip_and_scale():
    weights = np.zeros((483, 14), np.float32)
    weights[480:, :3] = np.eye(3)
    weights[4, 3], weights[27, 4] = 0.2, 0.3
    raw = source_model("velocity", actor_weights=weights, bias=np.zeros(14, np.float32))
    unit, scaled = cpu_session(build_adapter(raw)), cpu_session(build_adapter(raw, action_scale=0.7))
    feeds = _inputs(480)
    obs = feeds["obs"]
    obs[0, :6] = [1.1, 0.2, -0.4, 0.6, -0.3, 0.7]
    obs[0, 34:48] = -500
    obs[0, 48:51] = [1.3, -1.1, 3]
    a, h, c = unit.run(ACTIONS, feeds)
    a_scaled, hs, cs = scaled.run(ACTIONS, feeds)
    np.testing.assert_allclose(HOME_ROBOTD + a, HOME_ROBOTD + 0.7 * a_scaled, atol=1e-7, rtol=0)
    np.testing.assert_array_equal(h, hs)
    np.testing.assert_array_equal(c, cs)
    assert h.shape == (1, 1, 480)
    frames = h.reshape(10, 48)
    np.testing.assert_array_equal(frames, np.tile(frames[0], (10, 1)))
    np.testing.assert_array_equal(frames[0, :6], obs[0, [3, 4, 5, 0, 1, 2]])
    np.testing.assert_allclose(frames[0, [8, 10, 17, 19]],
                               [-0.0390209795, 0.0341209795, 0.0390209795, -0.0341209795], atol=1e-8)
    np.testing.assert_array_equal(frames[0, 34:], np.zeros(14))
    np.testing.assert_allclose(c.ravel()[1:4], [0.40, -0.30, 1.0], atol=1e-7)
    obs[0, :6] += 1
    _, next_h, next_c = unit.run(ACTIONS, {"obs": obs, "h_in": h, "c_in": c})
    new_frames = next_h.reshape(10, 48)
    np.testing.assert_array_equal(new_frames[:-1], frames[1:])
    np.testing.assert_array_equal(new_frames[-1, 34:], c.ravel()[1:15])
    assert next_c.ravel()[0] == 2
    assert not np.any(next_c.ravel()[15:])


def test_recovery_zero_goal_and_optional_physical_clip():
    weights = np.zeros((481, 14), np.float32)
    weights[-1, :] = 50.0
    bias = np.zeros(14, np.float32)
    bias[8] = 1.1
    raw = source_model("recovery", actor_weights=weights, bias=bias)
    feeds = _inputs(480)
    feeds["obs"][0, 48:51] = [9, 9, 9]
    train = cpu_session(build_adapter(raw)).run(ACTIONS, feeds)
    physical = cpu_session(build_adapter(raw, clamp_to_hd1910=True)).run(ACTIONS, feeds)
    np.testing.assert_array_equal(train[1], physical[1])
    np.testing.assert_array_equal(train[2], physical[2])
    np.testing.assert_allclose(train[2].ravel()[1:15], bias)
    assert train[0][0, 8] + HOME_ROBOTD[8] == pytest.approx(0.385)
    assert physical[0][0, 8] + HOME_ROBOTD[8] == pytest.approx(HD1910_PHYSICAL_LIMITS[8, 1])


def test_motion_closed_loop_and_pruning():
    raw = source_model("motion", opset=17)
    clip = MotionClip("roll", "roll_v2", 3, 34)
    ref = extract_motion_reference(raw, cpu_session(raw), clip)
    adapted = build_adapter(raw, clip=clip, reference=ref)
    _static_contract(adapted, 32, 17)
    assert not any("time_step" in i for n in adapted.graph.node for i in n.input)
    assert not any(initializer.name.startswith("source/table_") for initializer in adapted.graph.initializer)
    assert any(initializer.name == "source/weight" for initializer in adapted.graph.initializer)
    report = verify_models(adapted, raw, clip=clip)
    _metrics(raw, adapted, report)
    assert report["status"] == "VERIFY_OK", report
    assert report["max_target_error_rad"] < 1e-4
    assert report["inverted_finite"]
    assert report["traces"]["synthetic_roll"]["max_quaternion_tracking_error_rad"] < 0.005


@pytest.mark.parametrize("clip_frames", [1, 3])
def test_motion_heading_inversion_gyro_and_tilt_after_tail(clip_frames):
    raw = source_model("motion")
    clip = MotionClip("roll", "roll_v1", 3, 3 + clip_frames)
    ref = extract_motion_reference(raw, cpu_session(raw), clip)
    session = cpu_session(build_adapter(raw, clip=clip, reference=ref))
    feeds = _inputs(32)
    feeds["obs"][0, 5] = 1
    _, h, c = session.run(ACTIONS, feeds)
    matrix = quaternion_matrix(h.ravel()[15:19])
    yaw = 0.52 + 3 * 0.02
    np.testing.assert_allclose(matrix[:, 0], [np.cos(yaw), np.sin(yaw), 0], atol=1e-6)
    np.testing.assert_allclose(matrix.T @ [0, 0, -1], [0, 0, 1], atol=1e-6)
    assert not np.any(c)
    feeds["obs"][0, 5] = 0.1
    feeds["obs"][0, 2] = 1.2
    for _ in range(5):
        _, h, c = session.run(ACTIONS, {**feeds, "h_in": h, "c_in": c})
    candidate = quaternion_matrix(h.ravel()[15:19])
    assert h.ravel()[0] == clip.frames - 1
    assert rotation_error(candidate, matrix) == pytest.approx(10 * np.arctan(0.012), abs=2e-6)

    # Start an active policy with tilted gravity, then hold the body upright
    # and supply zero gyro. Only the complementary gravity correction can converge.
    feeds = _inputs(32)
    feeds["obs"][0, 3:6] = [np.sin(0.6), 0, -np.cos(0.6)]
    _, h, c = session.run(ACTIONS, feeds)
    feeds["obs"][0, 3:6] = [0, 0, -1]
    for _ in range(80):
        _, h, c = session.run(ACTIONS, {**feeds, "h_in": h, "c_in": c})
    expected = np.array([[np.cos(yaw), -np.sin(yaw), 0], [np.sin(yaw), np.cos(yaw), 0], [0, 0, 1]])
    assert rotation_error(quaternion_matrix(h.ravel()[15:19]), expected) < 0.001


def test_motion_cli_variant_and_no_overwrite(tmp_path, capsys):
    raw = source_model("motion")
    input_path = tmp_path / "raw.onnx"
    output_path = tmp_path / "output.onnx"
    actions_path = tmp_path / "actions.json"
    onnx.save(raw, input_path)
    actions_path.write_text(json.dumps({
        "format": "xgoduck-supermimic-motion-actions", "version": 1, "fps": 50.0,
        "actions": {"roll": {
            "command_interface": "motion", "default_clip_id": 1,
            "trajectories": [{"clip_id": 1, "variant": "default", "start": 0, "end": 11},
                             {"clip_id": 2, "variant": "other", "start": 15, "end": 31}],
        }},
    }))
    selection = ["--actions-json", str(actions_path), "--action", "roll", "--variant", "other"]
    compile_args = ["compile", "--input", str(input_path), "--output", str(output_path), *selection]
    assert main(compile_args) == 0
    assert main(["verify", "--adapted", str(output_path), "--raw", str(input_path), *selection]) == 0
    stdout = capsys.readouterr().out
    assert '"status": "VERIFY_OK"' in stdout
    assert '"clip_frames": 16' in stdout
    original = output_path.read_bytes()
    assert main(compile_args) == 1
    assert output_path.read_bytes() == original


@pytest.mark.parametrize(("key", "value"), [
    ("joint_names", ",".join(reversed(JOINT_NAMES))),
    ("observation_names", "base_ang_vel,projected_gravity,joint_pos,joint_vel,actions,command"),
    ("observation_history_lengths", "1,10,10,10,10,1"),
    ("command_fields", "stand_zero"),
    ("command_task", "sitstand"),
    ("deploy_contract", MOTION_DEPLOY),
])
def test_source_metadata_conflict(key, value):
    model = source_model("velocity")
    props = {prop.key: prop.value for prop in model.metadata_props}
    helper.set_model_props(model, {**props, key: value})
    with pytest.raises(ValueError, match=key):
        inspect_source(model)


def test_motion_reference_bounds():
    raw = source_model("motion")
    invalid = MotionClip("roll", "bad", 58, 62)
    with pytest.raises(ValueError, match="clip end 62 exceeds joint_pos table length 60"):
        extract_motion_reference(raw, cpu_session(raw), invalid)


def test_plain_actor_with_newer_source_ir_still_emits_robotd_ir():
    raw = source_model("velocity")
    raw.ir_version = 11
    adapted = build_adapter(raw)
    assert adapted.ir_version == 10
    _static_contract(adapted, 480, 18)
