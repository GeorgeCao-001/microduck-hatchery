# SuperMimic 有状态策略适配

[开发机工具与命令](../tools/supermimic_adapter/README.md)将三种 SuperMimic Actor 接到 robotd 已有的 recurrent ONNX loader。产物输入为 float32 `obs [1,61]`、`h_in [1,1,S]`、`c_in [1,1,S]`，输出为 float32 `actions [1,14]`、`h_out [1,1,S]`、`c_out [1,1,S]`。ONNX 使用源 Actor 的核心 opset 17 或 18、IR ≤ 10，权重内嵌。robotd 清零 h/c 即回到首帧。

| 源策略 | 状态宽度 | 观测和状态 |
| --- | ---: | --- |
| Velocity 483D | 480 | h 保存 10 帧从旧到新的历史，首帧填满。将帧转为 term-major 后附上裁剪后的 3D 速度指令。c 保存步数和上一帧 Actor 原始动作。 |
| Recovery 481D | 480 | 历史编码同 Velocity，附恒零 1D goal。 |
| Motion 388D | 32 | h 保存相对片段游标、Actor 原始动作及躯干 WXYZ。c 恒为零。片尾游标保持在最后一帧，姿态继续跟踪。 |

robotd 观测源与关节顺序可查 [obs.rs](../src/libraries/duck-control/src/obs.rs) 和 [model.rs](../src/libraries/duck-control/src/model.rs)。适配器先加两套 home 的差值，把关节相对角转换到 XgoDuck 基准。每步使用自己保存的 Actor 原始动作。目标角先按 `Clip(HOME_XGODUCK + 0.35 * a_raw)` 计算，robotd 以 `HOME_ROBOTD + robotd_action_scale * actions` 还原目标角。14 维顺序跳过 mouth。

## Motion 取证与验证

真实 `policy_motion.onnx` 使用 `obs [1,388]`、`time_step [1,1]`，导出的 `joint_pos`、`joint_vel` 和 `body_quat_w` 提供参考数据。验收使用 `forward_roll_real` 的全局帧 `[1977,2148)`，共 171 帧，50 Hz 下建议时长 3.42 秒。

本次以真实模型 metadata 和本地 `microduck-supermimic-xgoduck` 的 SuperMimic 训练源码交叉确认布局。相关实现为 `tasks/env_cfgs.py` 的 Actor/goal 观测组、`representations.py` 的 `goal_window_indices`、`motion_goal_window`、`assemble_anchor_window`，以及 `utils/helpers.py` 的 `quat_to_rot6d`。指定的 `xgoduck.rs` 和 `shadow.rs` 在本次可用来源中缺失，经协调者批准使用上述取证及独立数值验证。

388D 按 `[48D proprio, 280D joint goal, 60D relative orientation]` 顺序拼接。前瞻从当前帧起步，每隔 5 帧取一帧，达到片段末尾后重复末帧。joint goal 每帧是 14D 关节位置加 14D 速度。每个姿态取当前机身的逆旋转乘参考 WXYZ，再按行展开旋转矩阵前两列。首帧由重力确定倾斜，并与片段起始参考的航向对齐。后续按 20 ms 积分陀螺，在有效重力下以 0.08 的增益作倾斜互补修正。

编译器只内嵌 `actions` 的反向依赖和选定片段的前瞻表。真实 `forward_roll_real` 验收中，原文件 26,880,568 B，产物 25,897,266 B，净减 983,302 B（3.66%）。原始 float32 Actor 权重保留约 25.60 MB，完整移除的全局参考初始化器约 1.25 MB，新增空间用于选定片段的前瞻表和适配图。尺寸节省量取决于源模型和所选片段。

`verify` 以独立 NumPy 观测和姿态参考驱动原始 Actor，并比较 robotd 恢复出的目标角。结果按训练 soft limits 和 HD1910 标定范围分别列出超限关节和最大幅度，并区分适配目标、裁剪前目标、合成输入关节轨迹和 Motion 片段参考角。默认只对训练范围裁剪。选择 `--clamp-to-hd1910-limits` 时使用两范围交集。测试延迟来自开发机 CPU，板端延迟须单独验收。

## 板端注册与回滚

历史板端记录标识原版构建为 `1fa8438-feetech-ft6-control.43`，上游修订为 `1fa84386f07884e27866411bc1ba166977bced95`。上游修订的 recurrent loader 和 IPC 类型与本次核对的接口一致。该公开修订的 IPC 常量为 37，且其 robotd CLI 源码没有 `validate-policy` 子命令。指定 FT 构建的历史记录有该命令字符串，板端命令可用性和当前实机仍待核验。[上游 loader](https://github.com/pollen-robotics/microduck/blob/1fa84386f07884e27866411bc1ba166977bced95/duck-control/src/policy.rs#L552-L643) · [上游 IPC](https://github.com/pollen-robotics/microduck/blob/1fa84386f07884e27866411bc1ba166977bced95/duck-ipc-proto/src/lib.rs#L2242-L2266)

先运行默认 dry-run，查看计划、配置片段和回滚命令。

```sh
python3 scripts/install-supermimic-policy.py --mode walk walk-adapted.onnx
python3 scripts/install-supermimic-policy.py --mode recovery recovery-adapted.onnx
python3 scripts/install-supermimic-policy.py --mode motion forward_roll-adapted.onnx
```

- `walk` 调用 `robot.loadPolicy` 注册 `walk` slot。Recovery 和 Motion 通过 `robot.setSkill` 注册技能。名称默认为 ONNX 的源动作，可用 `--name` 更改。默认 gain ratio 为 1.0，时长读取编译产物的推荐值（Recovery 默认 2.0 秒，可用 `--duration` 调整）。
- 当本地存在 `/opt/robot/feetech-ft5-r5/robotd`，脚本使用同一二进制执行 `validate-policy <onnx>`，仅给该子进程注入 `ORT_DYLIB_PATH=/opt/robot/feetech-ft5-r5/onnxruntime/libonnxruntime.so.1.28.0`。子命令缺失或返回失败时停止注册并输出其诊断。开发机上缺少二进制时会标明板端验模已跳过。
- `--apply` 将产物复制到 `/var/lib/robot/supermimic/<slot_or_skill>/<onnx-basename>`，然后通过 `/run/robotd.sock` 发送换行分隔的 JSON-RPC 2.0 请求。目录有 `deployment-contract.json` 或同名目标文件时停止。用新文件名更新。脚本仅发出注册或回滚 RPC。注册的 `accepted` 表示已受理，原版 daemon 自行持久化和重载，切换时可能返回 home。
- 在 `/etc/robot/feetech-ft5/robotd.toml` 的 `[policy]` 中让 `head_lowpass` 和 `legs_lowpass` 都等于 1.0。Walk 的 `[policy].action_scale` 必须等于编译参数 `--robotd-action-scale`，默认 1.0。脚本会把同一编译值用于技能 RPC 的 `action_scale`。若编译时使用 0.7，Walking 配置也用 0.7，技能注册会自动使用 0.7。板端配置由运维人员维护。
- dry-run 会输出对应的 `--rollback --apply` 命令。它清除 walk slot override 或该技能 override，并保留已复制文件。若替换了已有自定义策略，记下原有路径和技能参数，以便按原参数恢复。

当前验收覆盖本地 ORT、临时部署目录和 mock Unix socket。实板的验模、载入时序、目标执行、标定边界和耗时留待独立的设备验收。
