# MicroDuck 四组动作 · MuJoCo 交接

四组轨迹均记录自 MicroDuck Alpha 在 MuJoCo 4.0.1 平地场景里的闭环仿真。每组连续跑了三轮。用导出的电机目标重新驱动同一 MJCF，四组都完成三轮，基座 XY 与 15 个关节位置逐帧复现。采样时无非足部触地，关节状态均在模型限位内。

| 动作 / 文件名 | 单周期 | 50 Hz 帧数（含末帧） | 仿真实测 |
| --- | ---: | ---: | --- |
| 闪身步 `zigzag` | 6.4 s | 961 | 六次斜移的前进分量为 9.7–11.2 cm，横移分量为 5.2–5.9 cm，三轮累计前进 62.2 cm。平面峰值速度 35.7 cm/s，基座偏航绝对值最高 9.8°。 |
| 机器人卡顿舞 `glitch` | 4.0 s | 601 | 两级转头、定格、短促回摆。头部偏航关节达到 −25.6° 至 +32.3°，基座最大平移 0.68 mm。 |
| 鸭鸭旋风 `turn` | 5.6 s | 841 | 左转踏步约 42.8–47.2°，右转回正，点头加歪头收尾。三轮结束时相对初始朝向偏差 4.0°。 |
| 捧腹大笑 `laugh` | 4.8 s | 721 | 每轮三次俯身、抬头和六次张嘴。基座峰值前俯 10.5°，头部朝下最大 24.7°，鸭嘴最大开角 15.8°，全程双足接触。 |

闪身步保留聊天里的 6.4 s 节拍。每个半周期先在约 1 s 内完成主要位移，随后刹步定格。实测稳定区间取 **1.20–3.20 s** 和 **4.40–6.40 s**，六段的最大基座偏移为 **5.3 mm**。导出只保留了原 GIF 文件名，动作依据文字描述还原。两组附加舞蹈采用聊天里的卡顿舞和旋转舞，旋转幅度按本模型的实测表现选为约 45°。

## 回放与训练

在解压后的目录使用 Python 3.12。训练用 CPU 即可。

```bash
python -m pip install mujoco==4.0.1 numpy
python replay.py all
python replay.py zigzag --viewer
```

```bash
python -m pip install gymnasium stable-baselines3
python train.py zigzag --steps 1024
python train.py laugh --steps 100000
```

`replay.py` 从首帧快照初始化一次，以 200 Hz 积分，每 4 个物理步更新电机目标。连续三轮内基座自由运动，闪身步使用累计世界坐标。末帧供计算最后一步的跟踪误差，若直接把一个周期的首尾控制帧改为取模播放，接触、关节速度和基座位姿可能出现跳变。

`train.py` 提供 `MicroDuckDanceEnv` 和 PPO 命令，动作是 15 路位置目标残差。零残差使用示教电机目标。训练从第一轮随机相位的实测仿真状态起步，奖励跟踪关节角/速度、基座位置/姿态、脚接触与嘴部开角。四个动作均已完成 1,024 步 PPO 运行和保存测试。零残差通过全部四段回合，短训用于验证训练入口，策略收敛和扰动成功率尚未测量。

## 接到已有的训练工程

```python
import numpy as np

with np.load("../../actions/zigzag/v1/zigzag.npz") as data:
    demo = dict(data)

i = 100  # 2.0 秒
names = demo["joint_names"]
q_ref = demo["joint_pos_rad"][i]           # 跟踪奖励
qd_ref = demo["joint_vel_rad_s"][i]
q_target = demo["ctrl_target_rad"][i]      # 位置伺服输入或行为克隆标签
root_xy = demo["root_xyz_m"][i, :2]        # 世界坐标，跨周期累计
left_right_contact = demo["foot_contact"][i]
```

- `qpos` 为原生 MuJoCo 状态，长 22；`qvel` 长 21。根坐标是 X 前、Y 左、Z 上，米和秒为基本单位，四元数顺序是 WXYZ。跨模型按名称匹配关节和执行器。
- 按官方 14 路策略顺序导出腿部和头颈关节，`jaw` 在电机数组末尾。由于 MJCF 中的鸭嘴挂在头部，原生 `qpos/qvel` 把它排在右腿关节前面；`qpos_joint_adr`、`qvel_joint_adr` 给出从原生状态到电机顺序的映射。
- `ctrl_target_rad[i]` 在 `time_s[i]` 下发并作用到下一步。`joint_pos_rad[i]` 是当前时刻实际关节角。把两者分别用于控制标签和状态模仿。
- `foot_contact` 顺序为左、右，来自足底碰撞体与地面的接触；`foot_site_xyz_m` 为官方足部 site 的世界坐标，接触时 site 的 Z 值可高于地面。接触按离散帧数据使用。
- `command13` 是生成示教时给官方策略的速度和姿态命令。算法可用这些命令做条件输入，关节级参考使用 `joint_pos_rad` 或 `ctrl_target_rad`。
- 一个训练步取一帧。使用自定义初始 XY 或朝向时，将参考基座和双足在地平面上按同一初始 SE(2) 变换对齐。现有 14 路 mjlab 工程可按名称取前 14 路，嘴部开角用 `jaw_target_rad` 单独驱动。完整仿真嘴部动作使用包内 MJCF。

CSV 的 `*_50hz.csv` 是逐帧人工查看版，`*_keyframes.csv` 是按动作拍点抽取的关键帧。它们使用统一的 `q_*`、`qd_*` 和 `target_*` 列名。NPZ 还包含 `actuator_force_nm`、`integration_state` 和完整原生状态。模型细节与量化结果分别见 `model/` 和 `rollout_metrics.json`。

## 所用模型与改动

- 躯体采用 Pollen Robotics 的官方平地 Ground Contact MJCF，动作采样使用公开的 `velstand`（闪身、踏转）和 `alpha_stand`（卡顿、大笑）闭环策略。交付包使用 MJCF 原有的腿和头颈位置执行器，模型与数据已经配套；BAM、改版 MJCF 和随机地面需要按各自环境重新验证。公开策略无需下载即可用交付包回放和训练残差。 [官方仿真模型固定版本](https://github.com/pollen-robotics/microduck_rl/tree/0daab160d3fb1c2cbaba16a4a19052f36709dd9e/src/mjlab_microduck/robot/microduck) · [官方策略固定版本](https://huggingface.co/pollen-robotics/microduck-policies/tree/236d1835b03ac7b45d962efbf2fe3a6940206112)
- 新增 `jaw` 铰链和位置执行器，开口方向和铰链位置参照 Pollen 官方浏览器模拟器。范围 0–0.32 rad，模型采用近似的 4 g 可动下颌。原始网格由 Pollen Robotics 提供，仍为 CC BY-NC-SA 4.0，网格未修改。脚本和修改后的 MJCF 以包内许可文件为准。 [官方鸭嘴动画实现](https://huggingface.co/spaces/pollen-robotics/microduck-simulator/blob/efedf47f4d4ae52d17ad2e108a5b8795d41537a3/app/src/game/duck.js#L297) · [网格许可](https://creativecommons.org/licenses/by-nc-sa/4.0/)
