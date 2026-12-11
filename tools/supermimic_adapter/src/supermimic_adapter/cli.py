"""Command line for offline compilation and verification."""

import argparse
import json
import os
import sys

from pathlib import Path
from tempfile import NamedTemporaryFile

from .contracts import clip_for_mode, inspect_source
from .graph_builder import build_adapter, cpu_session, extract_motion_reference, read_source
from .verify import verify_models


def _compile(args):
    raw = read_source(args.input)
    contract = inspect_source(raw)
    clip = clip_for_mode(contract, args.actions_json, args.action, args.variant)
    reference = extract_motion_reference(raw, cpu_session(raw), clip) if clip else None
    adapted = build_adapter(
        raw, clip=clip, reference=reference, action_scale=args.robotd_action_scale,
        clamp_to_hd1910=args.clamp_to_hd1910_limits,
    )
    data = adapted.SerializeToString()
    with NamedTemporaryFile(dir=args.output.parent) as stream:
        stream.write(data)
        stream.flush()
        os.link(stream.name, args.output)
    print(json.dumps({
        "status": "COMPILE_OK", "mode": contract.mode, "state_size": contract.state_size,
        "source_bytes": args.input.stat().st_size, "adapted_bytes": len(data),
        "output": str(args.output),
    }))
    return 0


def _verify(args):
    raw, adapted = read_source(args.raw), read_source(args.adapted)
    contract = inspect_source(raw)
    clip = clip_for_mode(contract, args.actions_json, args.action, args.variant)
    report = verify_models(adapted, raw, clip=clip)
    report.update(source_bytes=args.raw.stat().st_size, adapted_bytes=args.adapted.stat().st_size)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "VERIFY_OK" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    compile_cmd = commands.add_parser("compile", help="create a standalone robotd ONNX")
    compile_cmd.add_argument("--input", required=True, type=Path)
    compile_cmd.add_argument("--output", required=True, type=Path, help="new output file")
    compile_cmd.add_argument("--robotd-action-scale", type=float, default=1.0)
    compile_cmd.add_argument("--clamp-to-hd1910-limits", action="store_true")
    compile_cmd.set_defaults(run=_compile)
    verify_cmd = commands.add_parser("verify", help="run an independent CPU closed-loop comparison")
    verify_cmd.add_argument("--adapted", required=True, type=Path)
    verify_cmd.add_argument("--raw", required=True, type=Path)
    verify_cmd.set_defaults(run=_verify)
    for command in (compile_cmd, verify_cmd):
        command.add_argument("--actions-json", type=Path)
        command.add_argument("--action")
        command.add_argument("--variant")
    args = parser.parse_args(argv)
    try:
        return args.run(args)
    except Exception as error:
        print(f"supermimic-adapter {args.command}: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
