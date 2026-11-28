"""CPU-only metadata hook, called explicitly from a user-owned training launcher."""
import hashlib
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

STATES = ('starting', 'running', 'completed', 'failed', 'stopped')


def _atomic(path, payload):
    temporary = path.with_name(path.name + '.pending-' + uuid.uuid4().hex[:8])
    try:
        temporary.write_text(payload)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def begin_run(run_dir, *, task_id, policy_name, experiment_name, algorithm,
              effective_config, planned_iterations, start_index=0,
              task_config_revision=None, source=None, resume=None):
    directory = Path(run_dir).resolve()
    if not directory.is_dir():
        raise ValueError('请传入自己的训练启动器已创建的运行目录')
    for value in (task_id, policy_name, experiment_name, algorithm):
        if not isinstance(value, str) or not value.strip():
            raise ValueError('注册任务 ID、策略名称、实验名称和算法必须明确提供')
    if type(planned_iterations) is not int or planned_iterations <= 0 or type(start_index) is not int or start_index < 0:
        raise ValueError('迭代计数必须为合法整数')
    manifest = directory / 'manifest.json'
    frozen = directory / 'params/effective_config.json'
    if manifest.exists() or frozen.exists():
        raise FileExistsError('每次训练或续训需要独立运行目录；不覆盖已有记录')
    content = json.dumps(effective_config, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n'
    record = {'schema_version': 1, 'run_id': 'run-' + uuid.uuid4().hex,
              'task_id': task_id, 'policy_name': policy_name, 'experiment_name': experiment_name,
              'algorithm': algorithm, 'started_at': datetime.now(timezone.utc).isoformat(),
              'ended_at': None, 'run_state': 'starting',
              'iteration': {'counter_kind': 'zero_based_absolute', 'start_index': start_index,
                            'planned_this_run': planned_iterations},
              'config': {'effective_path': 'params/effective_config.json',
                         'effective_sha256': hashlib.sha256(content.encode()).hexdigest(),
                         'task_config_revision': task_config_revision},
              'source': source or {}, 'resume': resume}
    frozen.parent.mkdir(parents=True, exist_ok=True)
    _atomic(frozen, content)
    _atomic(manifest, json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return record


def mark_state(run_dir, run_id, state):
    if state not in STATES:
        raise ValueError('运行状态无效')
    path = Path(run_dir).resolve() / 'manifest.json'
    record = json.loads(path.read_text())
    if record['run_id'] != run_id:
        raise ValueError('运行 ID 不匹配')
    record['run_state'] = state
    if state in ('completed', 'failed', 'stopped'):
        record['ended_at'] = datetime.now(timezone.utc).isoformat()
    _atomic(path, json.dumps(record, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return record
