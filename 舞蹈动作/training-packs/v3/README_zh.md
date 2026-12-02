# MicroDuck 舞蹈训练 V3

16 个完整示教动作，每个有两套 50 Hz 轨迹。`position` 使用原始 Alpha 平地位置执行器，`hd` 使用飞特 HD‑1910‑C001 官方 7.4 V BAM M6 参数。两套都由电机命令在 200 Hz MuJoCo 中生成，32 段全长开环复播均逐帧复现记录的基座 XY 和关节角，记录帧没有非足部触地，结束为双足站立。

## 1. 从开源项目转录的 3 段

| 动作 | 文件名 | 选择与改编 |
| --- | --- | --- |
| Electric Slide 电滑步 | `open_electric` | 使用 Got a Talent Dance2 作者公开的 20 s 时间轴和配套 ONNX。含右移、左移、后撤、前后摇步、两段转向及退出站姿。源时间轴保留原指令，额外加 1.4 s 回稳。转角是各自执行器模型的实测值。 |
| 节拍交替转身 | `open_edge_21` | 从 `synthetic_21.npz` 取源 39–47 s，将高频变向和头部节拍编排转成平地全身轨迹。 |
| 反向转摆接俯身 | `open_edge_01` | 从 `synthetic_01.npz` 取源 44–52 s，保留相反方向的转摆、伸缩和下沉节拍，添加进出缓冲。 |

电滑步作者公开的模型卡给出 GitHub 训练来源 `SteveTarter/microduck-challenges`、训练提交 `238700562`。转录使用模型卡所附的实际 `timeline.json` 和 `policy.onnx`。 [GitHub 训练来源](https://github.com/SteveTarter/microduck-challenges) · [公开发布资产](https://huggingface.co/TheSauceman/microduck-got-a-talent-dance2/tree/ddc80ebd2aeeb9745d5b34d91308faa2e7e385a2)

EDGE 两段源自 `tomomimu12345/microduck-dance` 的公开 13 维命令库，源 Git 提交 `b1c751f`。本包适量放大平移、转向命令并用平地闭环控制录制实际状态与 15 路电机目标。该仓库 NOTICE 对命令和舞蹈数据注明非商业用途，本包这两段沿用此使用范围。 [GitHub 命令库](https://github.com/tomomimu12345/microduck-dance) · [数据使用条款](https://github.com/tomomimu12345/microduck-dance/blob/main/NOTICE)

另查阅了 MicroDuck Side‑Kick Dance 的节拍、摆腿和支撑脚奖励设计。 [GitHub 侧踢训练任务](https://github.com/pezzonovante7/microduck-sidekick-dance)

## 2. 七个旧动作的放大版

以下幅度是基准位置执行器版本的单次实测，HD 实测值另见 `rollout_metrics.json`。

| V2 动作 | V3 文件名 | 放大的测量量 |
| --- | --- | --- |
| 闪身步 | `zigzag_xl` | 两次前进 53.2 / 36.0 cm，左／右侧移 22.5 / 18.7 cm。V2 单次前进约 22–26 cm。V3 刹停后站定窗口内最大基座偏移 1.0 cm。 |
| 捧腹大笑 | `laugh_xl` | 躯干前俯 22.3°，头部最大低头 55.6°，V2 对应 19.3°、41.9°。鸭嘴按原铰链角度范围。 |
| 整圈旋转 | `spin_540` | 净转角约 544°，V2 约 360°。 |
| 双踢突进接转身 | `kick_turn_xl` | 突进 27.9 cm，主动踏转 237°，放大主要落在进身和转角。 |
| 后撤折返滑步 | `rebound_xl` | 后撤 38.8 cm，折返前进 55.7 cm，最后一段突进约 57 cm。 |
| 机器人卡顿舞 | `glitch_xl` | 放大分段转头和躯干配合，增加转头停拍时长。 |
| 鸭鸭旋风 | `turn_xl` | 首段左转 123°，V2 约 43–47°，接反向踏转和歪头。 |

## 3. 五个原创五段组合

| 动作 | 文件名 | 五段动作 |
| --- | --- | --- |
| 方形切步接俯身 | `box_pop` | 右横切 → 前突 → 左横切 → 后撤 → 俯身弹起 |
| 双向绕弧折返 | `orbit_rewind` | 斜后撤 → 顺时针绕弧 → 逆时针绕弧 → 斜前冲 → 低头急停 |
| 俯身双踢回旋 | `kick_rewind` | 俯身蓄力 → 左脚空踢 → 近半圈踏转 → 右脚空踢 → 斜撤定格 |
| 换脚芭蕾定格 | `ballet_switch` | 俯身预备 → 左腿单脚保持 → 双脚换支撑 → 右腿单脚保持 → 双脚复位 |
| 深俯身蛇形步 | `wave_slalom` | 深俯身 → 左斜前转 → 右斜前反转 → 后撤绕弧 → 俯身张嘴定格 |

## 4. 左腿单脚低头接右脚前踢

使用 `left_stand_kick`。动作时间线为 0–0.30 s 双脚站立，0.30–2.30 s 过渡到左脚并低头，2.30–3.80 s 独立左脚支撑停 1.50 s，3.80 s 开始向前送右腿并同步转头抬头。约 4.61 s 起收腿，5.10 s 起回双脚，6.28 s 起小步回到起点附近，9.22 s 起将头颈重合到首帧姿态。

| 实测项目 | 基准 | HD‑1910 |
| --- | ---: | ---: |
| 1.5 s 停顿的左脚唯一支撑比例 | 100% | 100% |
| 3.80–4.36 s 前踢送出阶段左脚唯一支撑比例 | 100% | 100% |
| 右脚沿起踢朝向的前移 | 11.8 cm | 11.4 cm |
| 停顿段头部平均低头角 | 31.3° | 32.1° |
| 踢腿阶段的最大上仰 | 7.3° | 4.0° |
| 从低头到前踢阶段头偏航关节转动范围 | 38.6° | 36.0° |
| 回站后的起点 XY 误差 | 1.4 cm | 1.5 cm |
| 回站后的最大头颈关节残差 | 0.19° | 1.37° |

示教用公开 Flamingo Cycle 保持左腿支撑，在右腿上增加由逆运动学得到的摆腿目标，在头颈上同时叠加低头、转头、抬头目标。用户已有站立策略本次按要求未接入。接到自有工程时，可先让现有策略负责移重和保持，然后在 `right_kick_look_up_and_turn` 阶段用关节名对齐 `motor_trim_rad` 做小范围残差训练。该字段给出 14 维示教目标增量，左腿支撑控制由已学策略及其残差保持。`ctrl_target_rad` 是整套示教最终的 15 路绝对目标。 [公开单腿控制策略](https://huggingface.co/RemiFabre/microduck-flamingo-cycle/tree/a69e4f6103a70e355983eb5d4e919da76778a40f)

## 5. HD‑1910 适配与训练

HD 轨迹是用飞特官方的 7.4 V 辨识参数重新积分录制的。用到的参数文件是 `model/feetech_hd1910_7_4v_m6.json`。本次台架模型假设额定点 7.4 V、P=5、2 A 电流限制，腿、头颈共14路，鸭嘴沿用 V2 位置舵机模型。原始 Alpha 质量与关节几何作为共同参考。不同实机的舵盘零位、关节符号、配件质量、供电低压和通信延时仍取决于队伍自己的模型。

主要微调为部分片段步进目标限速、组合节拍延长、平移和转向命令重标定、后撤段切换控制器。HD 与基准的实测幅度可以不同。例如基准闪身两次前进约 53/36 cm，HD 是约 67/18 cm；基准后撤 38.8 cm，HD 是 22.4 cm。32 条均保留在各自对应的执行器版本。 [飞特 HD-1910 官方规格](https://ftservo.github.io/ftservo-wiki/products/models/hd-1910-c001/main/) · [飞特官方 BAM](https://gitee.com/ftservo/ftservo-bam)

在解压后的文件夹用 Python 3.12。HD 用指定的飞特 BAM 版本。

```bash
python -m pip install mujoco==4.0.1 numpy gymnasium stable-baselines3
python -m pip install "better-actuator-models @ git+https://gitee.com/ftservo/ftservo-bam.git@bab3967811f0bec8b79898cb03e7f5812fe581f9"
python replay.py all --profile position
python replay.py left_stand_kick --profile hd --viewer
python train.py left_stand_kick --profile hd --steps 512
```

`../../actions/<动作>/v3/position` 与 `../../actions/<动作>/v3/hd` 下每个动作均有一个 NPZ、整段 CSV 和事件关键帧 CSV。正前为 +X、左为 +Y、角度为弧度、根四元数 WXYZ。使用 `joint_names` 映射关节。`stage_id` 和 `stage_names` 对应训练阶段，`phase` 是一段动作的归一化时间，参考窗口从起始姿态推进到结束姿态。`integration_state` 可用于参考状态初始化。使用 HD 参考训练时将角度目标送进 BAM，避免将角度当作力矩直接写入 HD 的 `data.ctrl`。

`train.py` 提供参考目标加残差的 Gymnasium PPO 环境，可作为已有训练工程的最小接入。回放和训练短测验证的是交付数据链路。真机和长周期扰动训练结果尚未测量。
