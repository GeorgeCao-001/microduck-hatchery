# SuperMimic → robotd

将 SuperMimic Velocity 483D、Recovery 481D 和 Motion 388D ONNX 编译成 robotd 的 61D 有状态 ONNX。编译和验证在开发机运行，板端部署流程见 [部署与验收](../../docs/SUPERMIMIC_ADAPTER.md)。

```sh
python3 -m venv /tmp/supermimic-adapter-venv
/tmp/supermimic-adapter-venv/bin/pip install -e tools/supermimic_adapter pytest
/tmp/supermimic-adapter-venv/bin/pytest -q -o cache_dir=/tmp/supermimic-pytest tools/supermimic_adapter/tests
```

Velocity 和 Recovery 根据静态观测形状和导出 metadata 自动识别。

```sh
supermimic-adapter compile --input policy_velocity.onnx --output walk-adapted.onnx
supermimic-adapter verify --adapted walk-adapted.onnx --raw policy_velocity.onnx
```

Motion 需要指定片段。省略 `--variant` 时按 actions JSON 的 `default_clip_id` 选取。验证使用同一片段参数。

```sh
supermimic-adapter compile --input policy_motion.onnx --actions-json motion_actions.json \
  --action forward_roll_real --output forward_roll-adapted.onnx
supermimic-adapter verify --adapted forward_roll-adapted.onnx --raw policy_motion.onnx \
  --actions-json motion_actions.json --action forward_roll_real
```

`compile` 创建新文件。目标角默认裁剪到训练 soft limits，可用 `--clamp-to-hd1910-limits` 裁剪到训练与 HD1910 标定范围的交集。`--robotd-action-scale` 默认为 `1.0`，设置其他值时板端的有效 scale 必须与编译值一致。成功验证打印 `VERIFY_OK`，附目标角、四元数、限位、复位及 WSL 单帧 CPU p99 指标。
