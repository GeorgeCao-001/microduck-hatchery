import importlib.util
import json
import socket
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import onnx
import pytest
from onnx import helper


@pytest.fixture
def installer(monkeypatch, tmp_path):
    script = Path(__file__).resolve().parents[3] / "scripts/install-supermimic-policy.py"
    spec = importlib.util.spec_from_file_location("install_supermimic_policy", script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "DEPLOY_ROOT", tmp_path / "deploy")
    monkeypatch.setattr(module, "ROBOTD", tmp_path / "robotd")
    monkeypatch.setattr(module, "SOCKET", tmp_path / "robotd.sock")
    return module


def _artifact(tmp_path, mode, *, action=None, scale="1.0", seconds="3.42"):
    path = tmp_path / "prepared.onnx"
    action = action or mode
    model = helper.make_model(helper.make_graph([], "metadata only", [], []), ir_version=8)
    helper.set_model_props(model, {
        "adapter_schema": "supermimic-robotd-stateful/v1",
        "source_mode": mode, "source_action": action,
        "robotd_action_scale": scale, "recommended_duration_s": seconds,
    })
    onnx.save(model, path)
    return path


def _payloads(output):
    return [json.loads(line) for line in output.splitlines() if line.startswith("{")]


@pytest.mark.parametrize(("mode", "source_mode", "action", "method", "rollback"), [
    ("walk", "velocity", None, "robot.loadPolicy", "robot.loadPolicy"),
    ("recovery", "recovery", None, "robot.setSkill", "robot.removeSkill"),
    ("motion", "motion", "forward_roll_real", "robot.setSkill", "robot.removeSkill"),
])
def test_dry_run_plan_and_rollback(installer, tmp_path, capsys, mode, source_mode, action, method, rollback):
    path = _artifact(tmp_path, source_mode, action=action)
    name = action or mode
    args = ["--mode", mode]
    assert installer.main([str(path), *args]) == 0
    output = capsys.readouterr().out
    assert "Dry run" in output and "Board validation skipped" in output
    assert "head_lowpass = 1.0" in output and "legs_lowpass = 1.0" in output and "action_scale = 1.0" in output
    assert "--rollback --apply" in output and "robot.do" not in output
    assert not installer.DEPLOY_ROOT.exists()
    (message,) = _payloads(output)
    target = installer.DEPLOY_ROOT / name / path.name
    if mode == "walk":
        expected = {"slot": "walk", "path": str(target)}
    else:
        expected = {"name": name, "path": str(target), "action_scale": 1.0,
                    "gain_ratio": 1.0, "duration": 3.42}
    assert message == {"jsonrpc": "2.0", "id": 2, "method": method, "params": expected}

    assert installer.main([*args, "--name", name, "--rollback"]) == 0
    (message,) = _payloads(capsys.readouterr().out)
    assert message["method"] == rollback
    assert message["params"] == ({"slot": "walk", "path": None} if mode == "walk" else {"name": name})


def test_conflicts_and_path_escape(installer, tmp_path, capsys):
    path = _artifact(tmp_path, "motion")
    args = [str(path), "--mode", "motion"]
    assert installer.main([*args, "--name", "../walk"]) == 1
    assert "single slot or skill name" in capsys.readouterr().err
    installer.DEPLOY_ROOT.mkdir()
    (installer.DEPLOY_ROOT / "outside").symlink_to(tmp_path, target_is_directory=True)
    assert installer.main([*args, "--name", "outside"]) == 1
    assert "escapes" in capsys.readouterr().err
    skill = installer.DEPLOY_ROOT / "motion"
    skill.mkdir()
    (skill / "deployment-contract.json").symlink_to(tmp_path / "missing")
    assert installer.main(args) == 1
    assert "deployment-contract.json conflicts" in capsys.readouterr().err
    assert not (skill / path.name).exists()


def test_validation_failure_precedes_copy_and_ipc(installer, tmp_path, monkeypatch, capsys):
    path = _artifact(tmp_path, "velocity")
    installer.ROBOTD.touch()
    calls = []

    def validate(cmd, **kwargs):
        calls.append(cmd)
        assert kwargs["env"]["ORT_DYLIB_PATH"] == installer.ORT_LIBRARY
        return SimpleNamespace(stdout="", stderr="unrecognized subcommand 'validate-policy'\n", returncode=2)

    monkeypatch.setattr(installer.subprocess, "run", validate)
    assert installer.main([str(path), "--mode", "walk", "--apply"]) == 1
    assert calls == [[str(installer.ROBOTD), "validate-policy", str(path)]]
    assert "unrecognized subcommand" in capsys.readouterr().err
    assert not installer.DEPLOY_ROOT.exists()


def test_apply_local_socket_with_scale_and_duration(installer, tmp_path, monkeypatch, capsys):
    path = _artifact(tmp_path, "motion", action="roll", scale="0.7")
    destination = installer.DEPLOY_ROOT / "roll" / path.name
    board_validator = installer.ROBOTD
    board_validator.touch()

    def validate(cmd, **kwargs):
        assert not destination.exists()
        assert cmd == [str(board_validator), "validate-policy", str(path)]
        assert kwargs["env"]["ORT_DYLIB_PATH"] == installer.ORT_LIBRARY
        return SimpleNamespace(stdout="validation succeeded\n", stderr="", returncode=0)

    monkeypatch.setattr(installer.subprocess, "run", validate)

    def receive(listener):
        with listener.accept()[0] as connection, connection.makefile("rb") as stream:
            handshake = json.loads(stream.readline())
            assert handshake == {"jsonrpc": "2.0", "id": 1, "method": "hello",
                                 "params": {"api_version": 43}}
            connection.sendall(b'{"jsonrpc":"2.0","id":1,"result":{"api_version":43}}\n')
            payload = json.loads(stream.readline())
            assert destination.read_bytes() == path.read_bytes()
            connection.sendall(b'{"jsonrpc":"2.0","method":"test.notification"}\n'
                               b'{"jsonrpc":"2.0","id":2,"result":{"accepted":true}}\n')
            return payload

    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.settimeout(5)
        listener.bind(str(installer.SOCKET))
        listener.listen()
        with ThreadPoolExecutor(max_workers=1) as executor:
            received = executor.submit(receive, listener)
            args = [str(path), "--mode", "motion", "--duration", "4.2", "--apply"]
            assert installer.main(args) == 0
            assert received.result(timeout=5) == {"jsonrpc": "2.0", "id": 2, "method": "robot.setSkill",
                "params": {"name": "roll", "path": str(destination), "action_scale": 0.7,
                           "gain_ratio": 1.0, "duration": 4.2}}
    assert "action_scale = 0.7" in capsys.readouterr().out
    assert installer.main(args) == 1
    assert "already exists" in capsys.readouterr().err
    assert list(destination.parent.iterdir()) == [destination]
