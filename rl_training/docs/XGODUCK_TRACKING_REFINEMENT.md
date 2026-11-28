# 平面跟踪续训：2026-10-13

用户要求：等待当前独立评估，如果跟踪误差不再改善，则增加运动误差约束后续训；恢复过程不得受新约束抑制。当前运行算法和教师选择不调整。

第 4000 轮评估已完成。恢复成功 1277/1280（99.77%）。从站立姿态开始的行走测试：平面相对误差 79.24%，转向相对误差 57.67%；第 2500 轮分别为 78.78%、56.68%，未观察到改善。

## 本次唯一的环境配置变化

在父运行完整冻结配置上增加以下两个原生 `RewardTermCfg`。PPO、双教师、BC 权重、观测、课程、推扰、域随机化、速度范围、姿态比例和评估标准均继承。

| 奖励项 | 权重 | 相对误差 |
| --- | ---: | --- |
| `relative_linear_velocity` | -0.3 | 平面速度向量误差 / 平面目标速度模长 |
| `relative_angular_velocity` | -0.5 | yaw 角速度绝对误差 / yaw 目标角速度绝对值 |

只计算目标幅度 > 0.05 的样本（平面单位 m/s，yaw 单位 rad/s）。设原始相对误差为 rho，损失为 `rho / (1 + rho)`，乘对应负权重，避免小目标产生无限大的惩罚。现有相对误差日志继续显示原始 MAPE，统计口径不变。原有绝对误差跟踪奖励保留。

## 恢复保护

共用原有恢复状态和完成条件：高度至少 0.107260769 m、倾角最多 25°、连续保持 0.5 秒。坐姿和倒地重置都会进入恢复状态，即便坐姿躯干直立，也不启用新惩罚。

仅在非恢复、非失败且高度/倾角合格时启用；用 0.5 秒从零渐入全权重。重新进入恢复或失去合格姿态时归零。原生奖励管理器在回合重置时清空渐入计时。惩罚不包含竖直速度或 roll/pitch 角速度。

## 运行方式

训练入口新增显式开关 `--flat-tracking-refinement`，只适用于混合任务的完整续训。未使用这个开关的任务及原默认配置不变。Web 有效配置记录 `tracking_refinement` 和逐字段 `resume_config_changes`。

源权重是已评估的 `model_4000.pt`，位于 `logs/rsl_rl/xgoduck_velstand/2026-10-13_05-20-59_czq_xgoduck_joint_teachers_resume500_metrics_async_fix_4096env_gpu1/`。GPU1、4096 环境、seed 42，恢复 actor、critic、PPO/BC 优化器和绝对轮数，追加 6000 轮，原生计数 4000–9999；物理现场和随机数现场重新创建。

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -u -B scripts/start_training.py \
  --task Mjlab-VelStand-Flat-XgoDuck \
  --resume-checkpoint /home/renatus/microduck-sim-feetch-czq/logs/rsl_rl/xgoduck_velstand/2026-10-13_05-20-59_czq_xgoduck_joint_teachers_resume500_metrics_async_fix_4096env_gpu1/model_4000.pt \
  --flat-tracking-refinement --iterations 6000 \
  --run-name czq_xgoduck_tracking_refine_resume4000_4096env_6000iter_gpu1
```

仅做一次 64 环境、5 轮 GPU 冒烟测试，输出和测试权重放 `/tmp`。通过后正常停止旧运行再启动本轮；源模型、父运行日志和已完成评估保留。TensorBoard 自动绑定新训练进程，Web 日志沿用原标准。

实际验证：唯一一次冒烟通过，目录 `/tmp/microduck-feetch-smoke-sh3izyjd`。旧 PID 4168055 已正常停止。新 PID 1051888、run_id `run-43a3199974a045448dc14ebab4eb9a17` 已确认 running，原生轮数从 4000 开始。TensorBoard 端口 34803。

新运行目录：`logs/rsl_rl/xgoduck_velstand/2026-10-13_08-29-55_czq_xgoduck_tracking_refine_resume4000_4096env_6000iter_gpu1`。Web 冻结配置差异只有 checkpoint 选择/运行身份/预算和新增的两个奖励项。

2026-10-13 用户要求先停止这轮混合训练。PID 1051888 已正常退出，运行标记 stopped，最后记录轮数 5646；最新已保存模型 model_5500.pt，第 5500 轮独立评估已完成：恢复 1280/1280，站立起点行走平面/yaw 相对误差 79.74%/57.90%。全部模型和日志保留，TensorBoard 已停止。偶尔强制推倒仅为用户提出的候选想法，未实现；没有启动新的行走教师训练。
