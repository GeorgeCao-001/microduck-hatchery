#!/usr/bin/env python3
"""Preview, register, or roll back an adapted ONNX using stock robotd."""

import argparse
import io
import json
import math
import os
import re
import secrets
import shlex
import shutil
import socket
import stat
import subprocess
import sys
from pathlib import Path

DEPLOY_ROOT = Path("/var/lib/robot/supermimic")
ROBOTD = Path("/opt/robot/feetech-ft5-r5/robotd")
ORT_LIBRARY = "/opt/robot/feetech-ft5-r5/onnxruntime/libonnxruntime.so.1.28.0"
SOCKET = Path("/run/robotd.sock")
CONFIG = "/etc/robot/feetech-ft5/robotd.toml"
SCHEMA = "supermimic-robotd-stateful/v1"
MODE_FOR = {"walk": "velocity", "recovery": "recovery", "motion": "motion"}
MAX_METADATA_ENTRY = 128 * 1024
DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def varint(stream):
    value = 0
    for shift in range(0, 64, 7):
        byte = stream.read(1)
        if not byte:
            raise ValueError("truncated ONNX protobuf")
        octet = byte[0]
        value |= (octet & 127) << shift
        if octet < 128 and (shift < 63 or octet <= 1):
            return value
    raise ValueError("invalid ONNX protobuf varint")


def protobuf_fields(stream, size, selected):
    """Read selected length-delimited fields and seek over the actor weights."""
    while stream.tell() < size:
        tag = varint(stream)
        field, wire = tag >> 3, tag & 7
        if field == 0:
            raise ValueError("invalid ONNX protobuf field")
        if wire == 0:
            varint(stream)
            continue
        if wire == 2:
            length = varint(stream)
        elif wire in (1, 5):
            length = 8 if wire == 1 else 4
        else:
            raise ValueError(f"unexpected ONNX protobuf wire type {wire}")
        if stream.tell() + length > size:
            raise ValueError("truncated ONNX protobuf field")
        if wire == 2 and field in selected:
            if length > MAX_METADATA_ENTRY:
                raise ValueError("ONNX metadata entry is too large")
            yield field, stream.read(length)
        else:
            stream.seek(length, os.SEEK_CUR)


def onnx_metadata(path):
    # ONNX ModelProto.metadata_props = 14, StringStringEntryProto.{key,value} = 1,2.
    # robotd owns full ONNX validation. This only reads deployment hints.
    props = {}
    if not path.is_file():
        raise ValueError(f"expected a readable ONNX file: {path}")
    with path.open("rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_size == 0:
            raise ValueError(f"expected a readable ONNX file: {path}")
        for _, entry in protobuf_fields(stream, info.st_size, {14}):
            pair = {field: value.decode("utf-8")
                    for field, value in protobuf_fields(io.BytesIO(entry), len(entry), {1, 2})}
            if pair.get(1) in props:
                raise ValueError(f"duplicate ONNX metadata field {pair[1]!r}")
            if 1 in pair:
                props[pair[1]] = pair.get(2, "")
    return props


def positive(name, value):
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be finite and positive")
    return value


def select_name(mode, name):
    if not name or re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}", name) is None:
        raise ValueError("use --name with a single slot or skill name containing letters, digits, _ or -")
    if mode == "walk" and name != "walk":
        raise ValueError("walk adapter must use the 'walk' slot")
    return name


def destination(name, source):
    root = DEPLOY_ROOT
    directory = root / name
    if root.is_symlink() or directory.is_symlink() or not directory.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"deployment directory escapes {root}: {directory}")
    if directory.exists() and not directory.is_dir():
        raise ValueError(f"deployment directory is not a directory: {directory}")
    contract = directory / "deployment-contract.json"
    if os.path.lexists(contract):
        raise ValueError(f"deployment-contract.json conflicts with adapter deployment: {contract}")
    target = directory / source.name
    if os.path.lexists(target):
        raise FileExistsError(f"deployment file already exists: {target}; use a new ONNX filename")
    return target


def stage_policy(source, target):
    root = target.parent.parent
    root.mkdir(parents=True, exist_ok=True)
    root_fd = os.open(root, DIR_FLAGS)
    try:
        try:
            os.mkdir(target.parent.name, dir_fd=root_fd)
        except FileExistsError:
            pass
        directory_fd = os.open(target.parent.name, DIR_FLAGS, dir_fd=root_fd)
    finally:
        os.close(root_fd)

    try:
        try:
            os.stat("deployment-contract.json", dir_fd=directory_fd, follow_symlinks=False)
        except FileNotFoundError:
            pass
        else:
            raise ValueError("deployment-contract.json appeared before copy")
        temporary = f".policy-{secrets.token_hex(12)}"
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW
        with source.open("rb") as contents:
            fd = os.open(temporary, flags, 0o644, dir_fd=directory_fd)
            try:
                with os.fdopen(fd, "wb") as output:
                    shutil.copyfileobj(contents, output)
                    output.flush()
                    os.fchmod(output.fileno(), 0o644)
                    os.fsync(output.fileno())
                os.link(temporary, target.name, src_dir_fd=directory_fd,
                        dst_dir_fd=directory_fd, follow_symlinks=False)
            finally:
                os.unlink(temporary, dir_fd=directory_fd)
            os.fsync(directory_fd)
    finally:
        os.close(directory_fd)


def request(method, params, request_id=2):
    return {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}


def _call(connection, stream, payload):
    connection.sendall((json.dumps(payload, allow_nan=False) + "\n").encode("utf-8"))
    for _ in range(100):
        line = stream.readline(64 * 1024 + 1)
        if not line.endswith(b"\n") or len(line) > 64 * 1024:
            raise RuntimeError("robotd closed the connection or sent an invalid response frame")
        reply = json.loads(line)
        if not isinstance(reply, dict) or reply.get("jsonrpc") != "2.0":
            raise RuntimeError("invalid robotd JSON-RPC response")
        if reply.get("id") != payload["id"]:
            continue
        if "error" in reply:
            raise RuntimeError(f"robotd rejected {payload['method']}: {reply['error']}")
        if not isinstance(reply.get("result"), dict):
            raise RuntimeError(f"invalid robotd result for {payload['method']}")
        return reply["result"]
    raise RuntimeError(f"no robotd response for {payload['method']}")


def send_rpc(payload):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(10)
        connection.connect(str(SOCKET))
        with connection.makefile("rb") as stream:
            _call(connection, stream, request("hello", {"api_version": 43}, request_id=1))
            result = _call(connection, stream, payload)
    if result.get("accepted") is not True:
        raise RuntimeError(f"robotd declined {payload['method']}: {result.get('reason') or result}")
    print(json.dumps(result))


def validate_policy(source):
    if not os.path.lexists(ROBOTD):
        print(f"Board validation skipped (binary absent at {ROBOTD})")
        return
    command = [str(ROBOTD), "validate-policy", str(source)]
    env = {**os.environ, "ORT_DYLIB_PATH": ORT_LIBRARY}
    result = subprocess.run(command, env=env, capture_output=True, text=True, timeout=60)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, end="", file=sys.stderr)
    if result.returncode != 0:
        raise RuntimeError(f"robotd validate-policy exited with status {result.returncode}")


def rollback_payload(mode, name):
    if mode == "walk":
        return request("robot.loadPolicy", {"slot": name, "path": None})
    return request("robot.removeSkill", {"name": name})


def _install(args):
    source = args.onnx
    if source is None or source.suffix.lower() != ".onnx":
        raise ValueError("provide a readable .onnx file")
    props = onnx_metadata(source)
    if props.get("adapter_schema") != SCHEMA:
        raise ValueError(f"expected an adapted ONNX with adapter_schema={SCHEMA}")
    expected = MODE_FOR[args.mode]
    if props.get("source_mode") != expected:
        raise ValueError(f"mode {args.mode!r} requires source_mode={expected!r}")
    name = select_name(args.mode, args.name or ("walk" if args.mode == "walk" else props.get("source_action")))
    scale = positive("robotd action scale", float(props["robotd_action_scale"]))
    target = destination(name, source)
    if args.mode == "walk":
        if args.duration is not None or args.gain_ratio is not None:
            raise ValueError("--duration and --gain-ratio apply only to skills")
        payload = request("robot.loadPolicy", {"slot": name, "path": str(target)})
    else:
        seconds = args.duration if args.duration is not None else float(props["recommended_duration_s"])
        gain = args.gain_ratio if args.gain_ratio is not None else 1.0
        payload = request("robot.setSkill", {
            "name": name, "path": str(target), "action_scale": scale,
            "gain_ratio": positive("gain ratio", gain), "duration": positive("duration", seconds),
        })
    print("Apply" if args.apply else "Dry run")
    print(json.dumps(payload))
    print(f"{CONFIG}\n[policy]\nhead_lowpass = 1.0\nlegs_lowpass = 1.0\naction_scale = {scale!r}")
    rollback = ["sudo", "python3", str(Path(__file__).resolve()), "--mode", args.mode,
                "--name", name, "--rollback", "--apply"]
    print(f"Rollback to stock default: {shlex.join(rollback)}")
    validate_policy(source.resolve())
    if args.apply:
        stage_policy(source, target)
        # Keep the published file if IPC outcome is ambiguous. The daemon may already reference it.
        send_rpc(payload)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("onnx", type=Path, nargs="?")
    parser.add_argument("--mode", choices=MODE_FOR, required=True)
    parser.add_argument("--name", help="skill name, defaults to the ONNX source action")
    parser.add_argument("--duration", type=float, help="skill seconds, defaults to the compile recommendation")
    parser.add_argument("--gain-ratio", type=float, help="skill gain multiplier, defaults to 1.0")
    parser.add_argument("--rollback", action="store_true", help="restore the slot or remove the skill override")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--dry-run", action="store_true", help="preview without copy or IPC (default)")
    operation.add_argument("--apply", action="store_true", help="perform the requested registration or rollback")
    args = parser.parse_args(argv)
    try:
        if args.rollback:
            if args.onnx is not None or args.duration is not None or args.gain_ratio is not None:
                raise ValueError("--rollback accepts a mode and skill name or walk slot only")
            name = select_name(args.mode, args.name or ("walk" if args.mode == "walk" else None))
            payload = rollback_payload(args.mode, name)
            print(json.dumps(payload))
            if args.apply:
                send_rpc(payload)
        else:
            _install(args)
    except (KeyError, OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"install-supermimic-policy: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
