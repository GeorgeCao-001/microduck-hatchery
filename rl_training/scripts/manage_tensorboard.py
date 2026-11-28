"""Attach, inspect or stop this workspace's per-run TensorBoard without touching training."""
import argparse
import json
import runpy
from pathlib import Path

WORKSPACE = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('attach', 'status', 'stop'))
    parser.add_argument('--launch-metadata', type=Path, required=True)
    args = parser.parse_args()
    path = args.launch_metadata.resolve()
    if path.parent != WORKSPACE / 'run_logs':
        parser.error('metadata must be in this workspace/run_logs')
    launch = json.loads(path.read_text())
    run = Path(launch['run_directory']).resolve()
    if WORKSPACE not in run.parents or Path(launch['workspace']).resolve() != WORKSPACE:
        parser.error('run belongs to a different workspace')
    functions = runpy.run_path('/home/renatus/rl-training-ui/integration/tensorboard_service.py')
    if args.action == 'attach':
        record = functions['start_tensorboard'](WORKSPACE, run, launch['run_id'], launch['pid'])
    elif args.action == 'stop':
        record = functions['stop_tensorboard'](run)
        print('TensorBoard stop requested; training is unaffected.')
    else:
        record = json.loads((run / 'tensorboard.json').read_text())
    print(json.dumps(record, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
