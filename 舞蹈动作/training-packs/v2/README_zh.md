# MicroDuck 大幅与进阶动作 · MuJoCo V2

本包包含 7 个动作。大幅闪身步和大幅捧腹大笑是修订版，新增三组由多段动作串联的进阶舞蹈，并附上机器人卡顿舞和鸭鸭旋风。每个动作都在 MuJoCo 4.0.1 的 Alpha 平地模型上记录了连续三轮，控制和记录频率为 50 Hz，物理步频率为 200 Hz。

| 动作 | 片段名 | 周期 | 实测幅度 |
| --- | --- | ---: | --- |
| 大幅闪身步 | `zigzag_wide` | 7.2 s | 单次前进 21.5–26.1 cm、横移 11.3–12.0 cm。每次落位后双脚定格约 2 s，定格期间基座最大平移 4.5 mm。 |
| 大幅捧腹大笑 | `laugh_wide` | 4.8 s | 三次俯身与抬头、六次鸭嘴开合。躯干前俯峰值 19.3°，头部从上仰 8.3° 到低头 41.9°，嘴部最大开角 18.2°。 |
| 整圈旋转接定格 | `spin_freeze` | 8.4 s | 转头领转、屈身蓄力、整圈踏转、刹步、俯身、起身、歪头张嘴、定格。踏转段实测 360–364°，基座最远偏离起点 3.5 cm。 |
| 双踢突进接转身 | `kick_turn` | 10.2 s | 蓄力、左脚空踢、落脚换重心、右脚空踢、斜前突进、踏转、俯身张嘴定格。双脚踢时脚端升高 2.6–3.1 cm，斜前突进 20.2–21.6 cm，踏转段 159–167°。 |
| 后撤折返滑步 | `rebound_shuffle` | 8.8 s | 后撤、制动、左斜前折返、向右横切、下沉点头、起身再突进、收步抬头。后撤 25.9–27.2 cm、折返前进 36.6–40.6 cm、右横切 12.0–13.0 cm。 |
| 机器人卡顿舞 | `glitch` | 4.0 s | 两级转头、定格和回摆。 |
| 鸭鸭旋风 | `turn` | 5.6 s | 左转踏步约 43–47°，右转回正，点头加歪头收尾。 |

旧版闪身步每次前进 9.7–11.2 cm，横移 5.2–5.9 cm。新版将姿态和步幅一起放大，周期从 6.4 s 延长到 7.2 s，使刹步后仍能定格两秒。旧版大笑躯干前俯 10.5°、头部低头 24.7°、鸭嘴开角 15.8°。新版主要加大躯干和头部的俯仰，鸭嘴开角接近模型 0.32 rad 的上限。

## 回放与训练

在解压后的文件夹中使用 Python 3.12。回放直接给配套 MJCF 的 15 个位置执行器下发记录的目标，由 MuJoCo 积分基座和关节运动。

```bash
python -m pip install mujoco==4.0.1 numpy
python replay.py all
python replay.py kick_turn --viewer
```

```bash
python -m pip install gymnasium stable-baselines3
python train.py rebound_shuffle --steps 512
```

`train.py` 使用以示教电机目标为基准的 15 路位置残差，训练过程包含姿态、基座、脚接触与嘴部跟踪奖励。7 组零残差回合各通过三轮，三个新增动作另通过 512 步 PPO 运行与保存测试。尚未测量 PPO 收敛后的成功率或真机表现。

## 将子动作接到已有训练任务

- `*_keyframes.csv` 按周期与拍点标出蓄力、摆腿、落脚、制动、转身、收尾等事件。`*_50hz.csv` 和 `*.npz` 含逐帧 `stage_id`。从同一 NPZ 中用 `stage_names[stage_id]` 读取对应事件名，用 `phase` 读取归一化节拍。
- `ctrl_target_rad` 是 15 路位置执行器目标，依次为官方 14 个腿部和头颈执行器加 `jaw`。模仿状态使用 `joint_pos_rad`、`joint_vel_rad_s`、`root_quat_wxyz`、`root_xyz_m` 和 `foot_contact`。按 `joint_names` 进行跨模型映射。
- 每帧的 `ctrl_target_rad` 执行至下一帧。轨迹末帧用于计算跟踪误差。闪身步及折返滑步保留累计世界位移，双踢后每轮会改变机身朝向。三轮之间的状态来自同一段连续积分。
- 闪身步关键定格分别从 1.60 s 和 5.20 s 开始。整圈旋转及双踢转身若要计算实际转角，先对 `root_rpy_rad[:,2]` 做 `np.unwrap`。
- 随时间变化的 `command13` 是给示教策略的条件之一。大笑额外写入了头俯仰目标偏移，双踢分段切换策略，右脚空踢用左脚策略的左右镜像。控制复现直接使用记录的 `ctrl_target_rad`。

## 仿真范围

7 个回放均从首帧状态起步，无非足部触地，基座 XY 和关节角在 50 Hz 记录帧逐一复现。记录帧状态均在关节限位内。200 Hz 积分子步检查的最大瞬时软限位偏差为 0.073°。量化细节见 `rollout_metrics.json`。使用其他 MJCF 或 BAM 执行器时，可把轨迹作为目标，在对应模型复测接触和扭矩。

动力学使用 Pollen Robotics 的 MicroDuck Alpha Ground Contact 模型和公开策略。配套 MJCF 使用与上一版相同的鸭嘴铰链。网格许可见 `model/LICENSE-MODELS.md`。 [官方模型](https://github.com/pollen-robotics/microduck_rl/tree/0daab160d3fb1c2cbaba16a4a19052f36709dd9e/src/mjlab_microduck/robot/microduck) · [官方策略](https://huggingface.co/pollen-robotics/microduck-policies/tree/236d1835b03ac7b45d962efbf2fe3a6940206112)
