# Microduck 新手项目指南

这是一个 **MuJoCo 仿真视觉跟随实验**：小鸭用头部相机寻找 ID 为 7 的 ArUco 标记，估计标记的位置，再控制自己的行走速度和转向，尽量与标记保持设定距离。

项目还包含一个独立的小工具，用来从实机摄像头采集相机标定照片。

## 1. 先运行起来

在项目根目录执行：

```sh
.venv/bin/python aruco_follow.py --show
```

窗口左侧是仿真全局视角，右侧是小鸭头部相机看到的画面。按 **Q** 或 **Esc** 退出。

当前机器已经配好 `.venv`。在新机器上，可用 Python 3.10 或 3.11 创建环境并安装依赖：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## 2. 目录框架

```text
Microduck/
├── aruco_follow.py          # 跟随实验入口：读取命令行参数并启动实验
├── capture_calibration.py   # 实机工具：定时保存相机标定照片
├── microduck/               # 自己维护的核心代码
│   ├── __init__.py          # 告诉 Python：这是一个代码包
│   ├── config.py            # 图像尺寸、标记 ID、尺寸和控制频率等配置
│   ├── scene.py             # 创建小鸭、相机、ArUco 标记和行走策略
│   ├── target.py            # 控制 ArUco 标记如何移动
│   ├── follower.py          # 识别标记、估计位置、计算跟随速度
│   └── simulation.py        # 组织主循环，保存日志、视频或显示画面
├── tests/
│   └── test_follower.py     # 控制器基础自动测试，不需要启动图形窗口
├── vendor/                  # 第三方模型、网格、策略和推理代码
│   ├── alpha_walking.onnx   # 行走策略
│   ├── alpha_stand.onnx     # 站立策略
│   └── microduck_runtime/   # 小鸭模型与策略运行代码
├── requirements.txt         # Python 依赖及版本
├── .gitignore               # 不需要提交到 Git 的文件规则
├── .venv/                   # 当前项目的 Python 虚拟环境，不提交
├── follow.csv               # 已有的一次实验数据
├── follow.mp4               # 已有的一次实验视频
└── calibration_images/      # 运行拍照工具后自动生成，不提交
```

`__pycache__/` 是 Python 自动生成的缓存目录，不需要阅读或修改。

## 3. 每个核心部分负责什么

| 文件 | 可以把它理解成 | 主要职责 |
|---|---|---|
| `aruco_follow.py` | 遥控器 | 接收 `--seconds`、`--distance` 等参数，然后启动实验 |
| `microduck/config.py` | 参数面板 | 集中保存常用数字，避免同一个配置散落在多个文件里 |
| `microduck/scene.py` | 舞台搭建 | 加载小鸭模型，设置头部相机，生成 ArUco 标记，加载 ONNX 策略 |
| `microduck/target.py` | 移动目标 | 按随机种子改变标记的速度和方向，并更新标记位置 |
| `microduck/follower.py` | 眼睛和大脑 | `observe()` 负责“看见并定位”，`command()` 负责“决定怎么走” |
| `microduck/simulation.py` | 总导演 | 把各个部分按顺序串起来，同时负责显示、录像、日志和评分 |
| `capture_calibration.py` | 拍照助手 | 每 3 秒从实机相机下载一张照片，按 Ctrl+C 停止 |
| `vendor/` | 零件仓库 | 保存上游提供的模型和策略，通常不要直接修改 |

## 4. 一次仿真是怎样运行的

```text
命令行参数
    ↓
scene.py 创建仿真世界
    ↓
每个控制周期：
target.py 移动标记
    ↓
头部相机生成图像
    ↓
follower.py / observe() 检测标记并估计位置
    ↓
follower.py / command() 计算前进速度 v 和转向速度 w
    ↓
ONNX 行走策略把速度指令转换成 14 个关节目标
    ↓
MuJoCo 计算关节、足地接触和小鸭运动
    ↓
simulation.py 显示画面并可选地写入 MP4、CSV
```

视觉检测频率是 **12.5 Hz**，行走策略频率是 **50 Hz**，MuJoCo 物理计算频率是 **200 Hz**。丢标时速度指令会立即清零，滤波和积分状态也会重置。

控制器只使用头部图像估计位置。CSV 中的真值距离和小鸭坐标仅用于评估，不会传给控制器。

## 5. 常用操作

### 重现实验并保存结果

```sh
.venv/bin/python aruco_follow.py --seed 7 --seconds 30 --distance 0.55 --video run.mp4 --csv run.csv
```

- `--seed 7`：固定目标运动的随机序列，方便重复实验。
- `--seconds 30`：运行 30 秒仿真时间。
- `--distance 0.55`：期望与标记保持 0.55 米距离。
- `--video run.mp4`：保存视频；不写这个参数就不录像。
- `--csv run.csv`：保存逐帧数据；不写这个参数就不生成日志。

CSV 中常用的列：

- `seen`：这一帧是否检测到标记，1 表示检测到，0 表示丢失。
- `cam_x, cam_y, cam_z`：标记在相机坐标系中的右、下、前位置，单位为米。
- `bearing_deg`：需要转过的相对角度，正值表示向左。
- `v_m_s, w_rad_s`：发送给行走策略的前进速度和偏航角速度指令。
- `truth_range`：评估用的真实水平距离。
- `duck_x, duck_y` 和 `tag_x, tag_y`：小鸭与标记在地面上的真实坐标。

### 采集实机标定照片

先确认设备已连接到代码中的相机地址，再运行：

```sh
.venv/bin/python capture_calibration.py
```

照片会保存到 `calibration_images/日期_时间/`。每次运行都会新建文件夹，不会覆盖之前的照片。相机地址在 `capture_calibration.py` 顶部的 `CAMERA_URL` 中修改。

### 运行基础测试

```sh
.venv/bin/python -m unittest discover -s tests -v
```

这些测试检查丢标停车、保持合适距离和正确转向等基础行为。

## 6. 想修改功能时，应该去哪里

- 修改标记 ID、标记大小、图像尺寸或控制频率：`microduck/config.py`。
- 修改目标如何随机移动：`microduck/target.py`。
- 修改检测算法、滤波、距离控制或转向控制：`microduck/follower.py`。
- 修改小鸭模型、相机安装方向或初始姿态：`microduck/scene.py`。
- 修改视频布局、CSV 内容、评分方式或主循环：`microduck/simulation.py`。
- 只改变跟随距离或实验时长：不需要改代码，使用命令行参数即可。

## 7. 模型和策略来源

项目随附的 MuJoCo 模型、网格、推理代码以及 `alpha_walking`、`alpha_stand` 策略取自 DuckPet 提交 `c200a60454bba35523064b49c7c6730737a2466f` 的运行时副本，保留上游 Apache-2.0 许可证。默认使用模型的位置执行器和公开步态策略。飞特版舵机参数、实机镜头标定和团队自训权重需单独适配。

[模型来源](https://github.com/a125477365/DuckPet/tree/c200a60454bba35523064b49c7c6730737a2466f/third_party/microduck_runtime) · [策略来源](https://huggingface.co/pollen-robotics/microduck-policies)
