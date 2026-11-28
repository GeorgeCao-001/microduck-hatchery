# microduck-sim-feetch-czq

基于 `/home/renatus/microduck-sim-clean-czq` 新建的独立工作区，使用陆吾公开的 **XgoDuck 整机模型和 HLS1910 / Feetech BAM M6 参数**。

本工作区注册 **`Mjlab-Velocity-Flat-XgoDuck`**（陆吾行走）、**`Mjlab-Velocity-Flat-Feetch`**（飞特行走）、**`Mjlab-VelStand-Flat-XgoDuck`**（行走 + 恢复）和 **`Mjlab-StandUp-Flat-XgoDuck-Teacher`**（独立恢复教师），均包含训练和回放配置；其余内置任务不注册。飞特接入见 [FEETCH_BAM.md](docs/FEETCH_BAM.md)，混合任务见 [XGODUCK_VELSTAND.md](docs/XGODUCK_VELSTAND.md)，恢复教师课程见 [XGODUCK_RECOVERY_TEACHER.md](docs/XGODUCK_RECOVERY_TEACHER.md)。已启动的任务列表服务需要重载本工作区才能显示新增任务。

## 当前状态

- 接入陆吾的网格、关节树、质量、惯量、站姿和碰撞配置；总质量约 **0.800 kg**。
- 使用公开 `1910_m6.json`，执行器类型为 `STS3215Actuator`，`kp_fw=5`，供电随机范围 7.4–8.0 V。
- 保留陆吾平地速度任务的出生高度、观测噪声、足底摩擦、推扰和奖励设置，以及 clean-czq 的训练、归一化和导出框架。
- CPU 静态导入、BAM 参数读取、MJCF 编译、14 个关节顺序和 19 个实体选择器检查通过。
- 2026-10-10 经用户授权完成一次 **64 环境、5 轮 GPU 训练试跑**，正常退出；训练收敛和实机迁移尚未验证。

运行确认 actor 观测为 61 维、critic 观测为 76 维，action 为 14 维。没有复制原工作区的日志、checkpoint、环境或定制训练启动脚本。

## 使用

统一使用服务器启动器，无需安装依赖：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq list-envs
```

小规模冒烟测试入口（本轮已运行一次，无需重复）：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -B scripts/smoke_velocity.py
```

该命令启动 **64 环境、5 轮 GPU 训练**，自动创建 `/tmp/microduck-feetch-smoke-*`，日志和测试权重均保存在其中。2026-10-10 已执行一次，结果见下方。

2026-10-10 按用户要求启动的正式行走训练（4,096 个环境、10,000 轮）已于北京时间 2026-10-11 01:50:27 完成。以下是历史命令，请勿重复启动：

```bash
CUDA_VISIBLE_DEVICES=1 PYTHONDONTWRITEBYTECODE=1 \
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -u -B scripts/train_velocity.py Mjlab-Velocity-Flat-XgoDuck \
  --env.scene.num-envs 4096 --agent.max-iterations 10000 \
  --agent.logger tensorboard \
  --agent.run-name czq_xgoduck_luwu_4096env_10000iter_gpu1 \
  --agent.resume False
```

本次从随机初始化开始，不恢复旧 MicroDuck 权重；核心 PPO 参数保持陆吾公开配置，每 250 轮保存权重。使用物理 GPU 1，进程内部显示为 `cuda:0`。规范日志入口的启动 PID 为 `1708848`。

训练目录：`logs/rsl_rl/xgoduck_velocity/2026-10-10_11-19-40_czq_xgoduck_luwu_4096env_10000iter_gpu1/`。控制台日志和启动元数据位于 `run_logs/2026-10-10_11-19-23_czq_xgoduck_luwu_4096env_10000iter_gpu1_web.log` 及同名 `.json` 文件。

今天 14:04 启动的旧训练 PID `4106650` 已按用户要求停止；其日志与已保存权重保留，停止时最近的权重为旧工作区本次 run 中的 `model_11750.pt`。

正式训练通过 `scripts/train_velocity.py` 写入 web v1 规范：UTC 运行目录、唯一 `run_id`、完整任务 ID、PPO、零起点与 10,000 轮预算，以及 `params/effective_config.json` 的完整有效配置和 SHA-256。初始化时状态为 `starting`，进入 PPO 时为 `running`，正常结束、异常或收到停止信号时分别更新为 `completed`、`failed`、`stopped`。原始 `params/agent.yaml`、`params/env.yaml`、TensorBoard 事件和 checkpoint 继续由 mjlab 写入同一目录。

web 钩子来自 `/home/renatus/rl-training-ui/integration/run_manifest.py`，仅复制到本工作区使用；没有修改 web 或共享环境。已用完整任务配置和 web 原有读取器通过 CPU 元数据检查。此入口支持本工作区单 GPU 从头训练，以及显式 `--warmstart-checkpoint` 的 actor 热启动；自动记录父运行和输入权重。跨任务迁移不恢复旧 critic、优化器和课程计数，普通全量 resume 暂不支持。

最初经原生入口启动的短暂运行已停止并保留，其目录 `2026-10-10_19-09-20_czq_xgoduck_luwu_4096env_10000iter_gpu1` 已补写真实 `stopped` 状态；当前运行使用上述 UTC 目录。旧 clean-czq TensorBoard 进程 `300145` 已按用户要求停止，`127.0.0.1:5181` 已释放，没有启动新的 TensorBoard 服务。

回放可指定权重；省略权重参数时自动选择新工作区对应实验目录下的最新权重：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  play Mjlab-Velocity-Flat-XgoDuck --checkpoint-file /绝对路径/model_XXXX.pt
```

导出继续使用包含观测归一化的入口：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python scripts/export.py Mjlab-Velocity-Flat-XgoDuck \
  --checkpoint-file /绝对路径/model_XXXX.pt --onnx-file /绝对路径/policy.onnx
```

从旧 MicroDuck 模型迁移已有权重时，观测与动作维度虽然相同，机器人几何和执行器已经改变。旧权重可作为迁移起点，但不代表新模型已验证。本目录保留 clean-czq 的 `scripts/train_actor_warmstart.py`，用于显式选择 actor 迁移或完整恢复；本次没有自动载入旧权重。

## 本轮试跑结果

2026-10-10，`Mjlab-Velocity-Flat-XgoDuck` 从随机初始化开始训练，64 环境 × 5 轮 × 每轮 24 步，累计 **7,680 个环境采样步**，进程退出码 0。

- 陆吾整机模型、BAM 执行器、域随机化、环境重置、PPO 更新和权重保存均正常执行。
- TensorBoard 记录 46 类标量、230 个样本，全部为有限值；5 轮的 `nan_state` 终止指标均为 0。
- 生成 `model_0.pt`、`model_4.pt` 和 ONNX 文件；本轮未单独验证 ONNX 推理或渲染。
- 策略仍频繁跌倒，5 轮不足以学会走路。本结果只说明短程仿真训练可以运行，不能证明步态收敛或与实机一致。

所有测试日志和权重位于 `/tmp/microduck-feetch-smoke-gpc4g_af/logs/rsl_rl/xgoduck_velocity/2026-10-10_18-54-10_xgoduck`；指标摘要位于 `/tmp/microduck-feetch-smoke-gpc4g_af/smoke_summary.json`，工作区内没有存放本轮训练日志。试跑进程已结束。

## 关键文件

| 文件 | 用途 |
|---|---|
| [规范训练入口](scripts/train_velocity.py) | web manifest、完整配置快照和生命周期；单 GPU 从头训练或 actor 热启动 |
| [任务注册](src/mjlab_microduck/tasks/__init__.py) | 注册平地速度任务，并移除当前进程中的其他任务注册 |
| [平地速度适配](src/mjlab_microduck/tasks/xgoduck_velocity_env_cfg.py) | 陆吾任务配置，调用 clean-czq 速度模板 |
| [机器人配置](src/mjlab_microduck/robot/xgoduck_constants.py) | 站姿、模型路径、碰撞和执行器设置 |
| [行走模型](src/mjlab_microduck/robot/xgoduck/robot_walk.xml) | 实际用于训练的 MJCF |
| [1910 参数](src/mjlab_microduck/robot/xgoduck/params/1910_m6.json) | 陆吾公开的 BAM M6 参数 |
| [飞特执行器适配](src/mjlab_microduck/actuator/friction_dr_bam.py) | 摩擦随机化和内部目标缓冲初始化 |
| [来源与接入说明](docs/模型来源与接入说明.md) | 固定版本、继承范围与验证边界 |
| [校验清单](SOURCE_PROVENANCE.json) | 文件 SHA-256 与共享 BAM 对照 |

## 与你的舵机配置的关系

当前直接采用陆吾模型的 **P=5**。你此前的 `舵机参数.xdat` 保存的是 EEPROM **P32 / D40 / I0**，本次没有更改硬件寄存器。训练可以先按公开模型进行，实机部署前需要核对运行时控制模式、增益、供电和零位，使部署设置与采用的仿真控制方式一致。

该整机模型使用陆吾 XgoDuck 的几何和约 0.8 kg 质量分布；此前 `microduck_hd1910_model` 中的 CAD 替换与暂估质量没有混入本工作区。
