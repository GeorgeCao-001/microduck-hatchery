# MicroDuck 动作轨迹与 MuJoCo 训练

同一动作的初版、V2 和 V3 可以在同一个动作目录找到。V3 的逐项 MP4 和前后滚翻 MP4 直接放在各自动作目录中。

## 动作索引

| 动作 | 轨迹 | 仿真视频 |
| --- | --- | --- |
| 电滑步组合 | [V3 open_electric](actions/open_electric/v3) | [MP4](actions/open_electric/01_open_electric.mp4) |
| 节拍交替转身 | [V3 open_edge_21](actions/open_edge_21/v3) | [MP4](actions/open_edge_21/02_open_edge_21.mp4) |
| 反向转摆接俯身 | [V3 open_edge_01](actions/open_edge_01/v3) | [MP4](actions/open_edge_01/03_open_edge_01.mp4) |
| 超幅闪身步 | [V1 zigzag](actions/zigzag/v1) · [V2 zigzag_wide](actions/zigzag/v2) · [V3 zigzag_xl](actions/zigzag/v3) | [MP4](actions/zigzag/04_zigzag_xl.mp4) |
| 深俯身捧腹大笑 | [V1 laugh](actions/laugh/v1) · [V2 laugh_wide](actions/laugh/v2) · [V3 laugh_xl](actions/laugh/v3) | [MP4](actions/laugh/05_laugh_xl.mp4) |
| 一圈半踏转 | [V2 spin_freeze](actions/spin/v2) · [V3 spin_540](actions/spin/v3) | [MP4](actions/spin/06_spin_540.mp4) |
| 双踢突进大转身 | [V2 kick_turn](actions/kick_turn/v2) · [V3 kick_turn_xl](actions/kick_turn/v3) | [MP4](actions/kick_turn/07_kick_turn_xl.mp4) |
| 大步后撤折返 | [V2 rebound_shuffle](actions/rebound/v2) · [V3 rebound_xl](actions/rebound/v3) | [MP4](actions/rebound/08_rebound_xl.mp4) |
| 大幅机械卡顿 | [V1 glitch](actions/glitch/v1) · [V2 glitch](actions/glitch/v2) · [V3 glitch_xl](actions/glitch/v3) | [MP4](actions/glitch/09_glitch_xl.mp4) |
| 大角度左右踏转 | [V1 turn](actions/turn/v1) · [V2 turn](actions/turn/v2) · [V3 turn_xl](actions/turn/v3) | [MP4](actions/turn/10_turn_xl.mp4) |
| 方形切步接俯身 | [V3 box_pop](actions/box_pop/v3) | [MP4](actions/box_pop/11_box_pop.mp4) |
| 双向绕弧折返 | [V3 orbit_rewind](actions/orbit_rewind/v3) | [MP4](actions/orbit_rewind/12_orbit_rewind.mp4) |
| 俯身双踢回旋 | [V3 kick_rewind](actions/kick_rewind/v3) | [MP4](actions/kick_rewind/13_kick_rewind.mp4) |
| 换脚芭蕾定格 | [V3 ballet_switch](actions/ballet_switch/v3) | [MP4](actions/ballet_switch/14_ballet_switch.mp4) |
| 深俯身蛇形步 | [V3 wave_slalom](actions/wave_slalom/v3) | [MP4](actions/wave_slalom/15_wave_slalom.mp4) |
| 左腿站立接右脚前踢 | [V3 left_stand_kick](actions/left_stand_kick/v3) | [MP4](actions/left_stand_kick/16_left_stand_kick.mp4) |
| 前滚翻 | [轨迹](actions/forward_roll) | [MP4](actions/forward_roll/forward_roll_comparison.mp4) |
| 后滚翻 | [轨迹](actions/backward_roll) | [MP4](actions/backward_roll/backward_roll_comparison.mp4) |
| 前进步态 | [轨迹](actions/walk_forward) | — |
| 后退步态 | [轨迹](actions/walk_backward) | — |

初版四组动作和 V2 进阶动作各有一份合辑。V3 另有一份包含 16 组动作的并排合辑。

| 版本 | 原始训练包 | 合辑 | 训练说明 |
| --- | --- | --- | --- |
| V1 | [ZIP](training-packs/v1/MicroDuck_MuJoCo_Training_Pack.zip) | [MP4](training-packs/v1/MicroDuck_MuJoCo_%E5%8A%A8%E4%BD%9C%E9%A2%84%E8%A7%88.mp4) | [说明](training-packs/v1/README_zh.md) |
| V2 | [ZIP](training-packs/v2/MicroDuck_MuJoCo_Training_V2.zip) | [MP4](training-packs/v2/MicroDuck_MuJoCo_%E8%BF%9B%E9%98%B6%E5%8A%A8%E4%BD%9C%E9%A2%84%E8%A7%88.mp4) | [说明](training-packs/v2/README_zh.md) |
| V3 | [ZIP](training-packs/v3/MicroDuck_MuJoCo_Training_V3.zip) | [MP4](training-packs/v3/MicroDuck_V3_%E5%85%A8%E9%83%A8%E5%8A%A8%E4%BD%9C%E5%B9%B6%E6%8E%92%E9%A2%84%E8%A7%88.mp4) | [说明](training-packs/v3/README_zh.md) |

## 数据与回放

- 舞蹈动作提供 `.npz` 回放、50 Hz 轨迹 CSV 和关键帧 CSV。V3 的 `position/` 和 `hd/` 分别对应基准位置执行器和 Feetech HD‑1910。
- 前后滚翻各有两种执行器的 200 Hz 回放和目标 CSV。逐次扰动试验、汇总和复用模型见 [滚翻训练目录](training-packs/rolls/)。
- 步态目录提供前进或后退的 50 Hz CSV。MATLAB 分支还提供 MAT 数据和速度分析。

在各版 `training-packs/` 子目录运行脚本，也可解压原始 ZIP 后按包内说明运行。HD‑1910 回放使用 Python 3.12 和 V3 说明中指定版本的飞特 BAM，训练依赖见各版说明。

下载或克隆仓库后，可在浏览器打开 [V3 动作与视频索引](training-packs/v3/%E5%8A%A8%E4%BD%9C%E4%B8%8E%E8%A7%86%E9%A2%91%E7%B4%A2%E5%BC%95.html) 连续浏览合辑与逐项演示。

```powershell
cd training-packs/v3
python -m pip install mujoco==4.0.1 numpy
python replay.py left_stand_kick --profile position --viewer
```

在仓库根目录可运行 `python training-packs/rolls/rollout_mujoco.py forward_position --viewer` 回放前滚翻。

## 模型与相关分析

模型和网格来源为 Pollen Robotics。STL 文件沿用 CC BY‑NC‑SA 4.0，MJCF 沿用 Apache 2.0。各模型目录保留了随附的许可文件与来源说明。[MicroDuck 上游项目](https://github.com/pollen-robotics/microduck_rl) · [网格许可](https://creativecommons.org/licenses/by-nc-sa/4.0/)

腿部机构、步态、舞蹈子动作、单腿接踢和滚翻的运动学分析见 [matlab 分支](https://github.com/GeorgeCao-001/microduck-hatchery/tree/matlab)。
