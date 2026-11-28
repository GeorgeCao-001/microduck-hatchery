# 飞特 HD1910 BAM 与平地任务

新增任务：`Mjlab-Velocity-Flat-Feetch`。陆吾任务 `Mjlab-Velocity-Flat-XgoDuck` 继续保留。

## 模型与文件

复用陆吾 `robot_walk.xml` 的结构、关节顺序、质量分布和碰撞模型；仅为新任务换用飞特 HD1910 执行器。平地环境、PPO、奖励、观测和动作设置继承陆吾任务。

- 参数：`src/mjlab_microduck/robot/xgoduck/params/ftservo_hd1910_m6.json`。
- 控制与摩擦适配：`src/mjlab_microduck/actuator/hd1910_bam.py`。
- 机器人配置：`src/mjlab_microduck/robot/feetch_constants.py`。
- 环境与 PPO 配置：`src/mjlab_microduck/tasks/feetch_velocity_env_cfg.py`。
- 来源：<https://gitee.com/ftservo/ftservo-bam>，提交 `4f7c0b0de3debf9c1ab254fc9654676e8aab9317`。
- 原文件：`bam/params/feetech_hd1910_7_4V/m6.json`、`bam/feetech/actuator.py`、`bam/model.py`，Apache-2.0。参数文件原样复制。

适配只在本工作区进行。共享 BAM 不含 HD1910，因此新配置只向当前 Python 进程注册小写 `hd1910` 工厂，解决厂家注册键 `HD1910` 与 JSON `hd1910` 的大小写差异。原 STS3215 工厂不替换。

使用厂家 HD1910 P 控制律：占空比 `clip((目标角度-当前角度)*P*0.163, -0.97, 0.97)`，再乘有效电压；电机扭矩包含反电动势。不使用陆吾 STS3215 的 `error_gain_ratio` 或内部目标速率限制。

新执行器覆盖 M6 二次摩擦项：仅在电机与外部扭矩符号不同且满足严格驱动/反驱动条件时启用，遵循厂家 `bam/model.py`。这是本地覆盖，陆吾的共享计算路径保持原样。BAM 原生摩擦随机化仍使用 0.9～1.1 倍率，黏性摩擦使用厂家参数名义值。

## 实机参数与当前假设

| 项目 | 新任务设置 | 依据或限制 |
|---|---|---|
| 舵机 P | 32 | 厂家 HD1910 控制类默认值，尚未验证实机一致 |
| 舵机 D / I | 未建模 | 厂家模型为纯 P；不是建议你把寄存器自动改成零 |
| 占空比上限 | 0.97 | 厂家控制类 |
| 电压 | 7.4～8.0 V | 沿用原任务电池随机化假设 |
| 压降系数 | 0～0.2 V/N·m | 沿用原任务假设 |
| 电压下限 | 7.0 V | 沿用原任务假设 |
| 指令延迟 | 3～6 个物理步，约 15～30 ms | 沿用原任务假设，不额外叠加 JSON 的实验采集延迟 |

此前用户参数资料含 P32 / D40 / I0；D40 的动态行为不在本纯 P 模型内。新任务不能称为用户这一批 HD-1910-C001 的实测辨识结果。后续可在 `feetch_constants.py` 单独调整 `kp_fw`，不影响陆吾任务；实机寄存器应在协议与配置确认后由用户调整。

## 使用与日志

查看两个任务（只做任务发现）：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq list-envs
```

新任务配置的实验目录为 `logs/rsl_rl/feetch_velocity/`，默认 run name 为 `feetch_hd1910`；陆吾仍用 `logs/rsl_rl/xgoduck_velocity/`。

后续授权训练时，经 `scripts/train_velocity.py` 启动并传入 `Mjlab-Velocity-Flat-Feetch`，继续使用 web v1 日志、UTC 运行目录、完整有效配置、配置 hash 和状态记录。有效配置还会冻结 BAM JSON 的完整参数、SHA-256 和厂家提交；修订 hash 包含新适配代码及参数文件。

新任务尚未启动 GPU 训练、物理步进或回放。原 `scripts/smoke_velocity.py` 仍针对陆吾任务，其既往 GPU 检查不能视作 Feetch 验证；后续首次 Feetch GPU 检查需授权，使用 64 环境、5 轮，所有产物放 /tmp。

## 本次检查结果

2026-10-10，CPU 正向接入检查通过：两个任务训练/回放配置可读取；官方 HD1910 M6 JSON 与原文件逐字节一致；陆吾参数 SHA-256 保持原值；实际执行器构造使用 HD1910 控制类；14 关节 MJCF 编译、armature 和扭矩范围检查通过；NumPy 参考与 Torch CPU 向量化摩擦在驱动/反驱动、不同符号、零速与等扭矩情形一致；控制律与反电动势计算一致；有效配置序列化通过。

检查文件和结果均在 `/tmp/feetch-bam-cpu-check-y5qj_quf/`，没有在工作区生成测试日志。没有进行 GPU 仿真、策略训练或实机验证。
