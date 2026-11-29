# MicroDuck MATLAB 轨迹、机构与运动学分析

本分支提供四项分析的 MATLAB 入口、正运动学函数、轨迹数据、结果图和 HTML 报告。滚翻项目还附带 MuJoCo 模型、200 Hz 控制轨迹、扰动试验和对照视频。

| 分析 | MATLAB 入口 | 数据与结果 | 报告 |
| --- | --- | --- | --- |
| 步态与腿部机构 | [microduck_leg_demo.m](MATLAB/microduck_leg_demo.m) | 50 Hz 前进与后退轨迹、足端运动学、接触时序和执行器载荷 · [数据](MATLAB/data) · [图表](MATLAB/figures) | [HTML](%E6%9C%BA%E6%9E%84%E4%B8%8E%E9%80%9F%E5%BA%A6%E5%88%86%E6%9E%90.html) |
| 舞蹈子动作 | [microduck_subunit_demo.m](%E8%88%9E%E8%B9%88%E5%AD%90%E5%8A%A8%E4%BD%9C_MATLAB/microduck_subunit_demo.m) | 200 Hz 左斜闪身、整圈踏转、左脚空踢和俯身抬头 · [数据](%E8%88%9E%E8%B9%88%E5%AD%90%E5%8A%A8%E4%BD%9C_MATLAB/data) · [图表](%E8%88%9E%E8%B9%88%E5%AD%90%E5%8A%A8%E4%BD%9C_MATLAB/figures) | [HTML](%E8%88%9E%E8%B9%88%E5%AD%90%E5%8A%A8%E4%BD%9C_MATLAB/%E8%88%9E%E8%B9%88%E5%AD%90%E5%8A%A8%E4%BD%9C%E9%80%9F%E5%BA%A6%E5%88%86%E6%9E%90.html) |
| V3 单腿接踢 | [microduck_v3_kick_compare.m](V3%E5%8D%95%E8%85%BF%E6%8E%A5%E8%B8%A2_MATLAB/microduck_v3_kick_compare.m) | 200 Hz 基准与 HD‑1910 的头脚同步、速度和回位 · [数据](V3%E5%8D%95%E8%85%BF%E6%8E%A5%E8%B8%A2_MATLAB/data) · [图表](V3%E5%8D%95%E8%85%BF%E6%8E%A5%E8%B8%A2_MATLAB/figures) | [HTML](V3%E5%8D%95%E8%85%BF%E6%8E%A5%E8%B8%A2_MATLAB/%E5%8D%95%E8%85%BF%E6%8E%A5%E8%B8%A2%E9%80%9F%E5%BA%A6%E5%AF%B9%E6%AF%94.html) |
| 前后滚翻 | [microduck_roll_compare.m](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/microduck_roll_compare.m) | 200 Hz 正运动学、双足速度、触地与两种执行器对比 · [数据](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/data) · [图表](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/figures) | [HTML](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB%E4%BB%BF%E7%9C%9F%E4%B8%8E%E6%9C%BA%E6%9E%84%E5%88%86%E6%9E%90.html) |

## 在本地运行

在 MATLAB 中进入对应的子目录并执行下列命令。脚本从各自的 `data/` 目录加载数据。把第一个 `false` 改成 `true` 可以播放动画，把第二个 `false` 改成 `true` 可以绘制图表。

```matlab
% 当前目录为 MATLAB
microduck_leg_demo('both', false, false)
% 当前目录为 舞蹈子动作_MATLAB
microduck_subunit_demo('all', false, false)
% 当前目录为 V3单腿接踢_MATLAB
microduck_v3_kick_compare(false, false)
% 当前目录为 前后滚翻_MATLAB
microduck_roll_compare(false, false)

```

- `MATLAB/microduck_leg_fk.m` 提供腿部正运动学与足端雅可比矩阵。其余三个项目的 `microduck_chain_fk.m` 用于计算关节链上的点与坐标轴。
- 在本地浏览器打开 HTML 报告可查看关联图表和视频。滚翻视频为 [前滚翻](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/videos/forward_roll_comparison.mp4) 和 [后滚翻](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/videos/backward_roll_comparison.mp4)。
- 各版舞蹈训练包、逐项视频和按动作整理的 MuJoCo 轨迹见 [training 分支](https://github.com/GeorgeCao-001/microduck-hatchery/tree/training)。
- 滚翻模型的 STL 网格来自 Pollen Robotics，沿用 CC BY‑NC‑SA 4.0。MJCF 沿用 Apache 2.0。[MicroDuck 上游项目](https://github.com/pollen-robotics/microduck_rl) · [模型许可](%E5%89%8D%E5%90%8E%E6%BB%9A%E7%BF%BB_MATLAB/v3_plant/model/LICENSE-MODELS.md)
