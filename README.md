# Microduck 仿真跟随

小鸭可以通过头部相机跟随指定物体（YOLO + ByteTrack），也可以跟随 ArUco 标记。两种模式都通过同一套速度控制器和 ONNX 步态策略驱动 MuJoCo 中的小鸭。

项目还包含一个独立的小工具，用来从实机摄像头采集相机标定照片。

## YOLO + ByteTrack 物体跟随

演示场景中有两只直径 15 cm 的三维足球，沿并排的弯曲轨迹移动。首次安装可沿用 ArUco 的 `.venv`；新环境先执行 `python3.10 -m venv .venv`。在项目根目录运行以下命令。[查看 10 秒仿真录像](yolo-demo.mp4)

```sh
.venv/bin/python -m pip install -r requirements.txt -r requirements-yolo.txt
.venv/bin/python yolo_follow.py --show --select click
```

默认权重为 `yolo11n.pt`。首次运行时 Ultralytics 会查找或下载权重。离线运行可以提前将权重放在项目根目录，或用 `--model /path/to/yolo11n.pt` 指定本地文件。[官方权重](https://huggingface.co/Ultralytics/YOLO11/blob/main/yolo11n.pt)

### 眼前有多个物体，怎么指定跟哪一个？

1. **选类别。** 默认的 `--target-class "sports ball"` 只考虑球。类别可填写当前模型的英文类别名或数字类别编号。
2. **点选具体物体。** 左侧是俯视图，右侧是头部相机画面。点选模式在首次出现候选框时暂停，等你用鼠标左键点击右图中的框。每个框的 `#数字` 是本次运行的 ByteTrack ID。选中的框变绿并显示 `LOCK`，小鸭开始跟随。在右图点击另一个框可换目标。框重叠时，尽量点击目标独占的区域，点击重叠处会选中较小的框。按 **Q** 或 **Esc** 退出。
3. **目标被挡住时看状态栏。** 显示 `LOST - holding` 时，小鸭会在该视觉周期把前进和转向指令归零。同一 ID 再次出现后恢复跟随。如果长时间遮挡导致目标获得新 ID，可以重新点击它。外观相近的物体交叉时，ByteTrack 也可能交换 ID，可通过绿色框确认。重新启动后 ID 会重新分配。[ByteTrack 跟踪说明](https://docs.ultralytics.com/modes/track/)

无窗口运行时，可按首次出现的候选框的位置选球，并保存画面和日志。

```sh
.venv/bin/python yolo_follow.py --target-class "sports ball" --select leftmost --seed 7 --seconds 10 --video yolo-run.mp4 --csv yolo-run.csv
```

| 参数 | 选择方式 |
| --- | --- |
| `--select click --show` | 适合明确指定眼前某个物体。先观察候选框，再用鼠标点选。 |
| `--select center` | 默认。首次选择框中心最靠近画面水平中线的实例。 |
| `--select leftmost` / `--select rightmost` | 首次选择最左 / 最右的实例，此后保持同一 ID。 |
| `--track-id 2` | 等待并跟随本次运行的轨迹 2。该 ID 未出现时速度指令为零。 |

### 30 秒仿真看起来像慢动作，怎么调？

先看窗口左上角的实时倍率。比如 `0.50x RT` 表示现实中过了 2 秒，仿真才推进 1 秒。结束时终端也会打印仿真时长、循环耗时和平均倍率。计时包括首帧推理，点选目标的等待时间另计。

**如果倍率偏低**，YOLO 每仿真秒要完成 25 次神经网络检测、光流和跟踪，每帧的实时预算只有 40 毫秒。显示双画面还需要额外渲染俯视图。ArUco 每秒只做 12.5 次标记检测。在这台 Apple 芯片 Mac 上，采用默认 CPU 配置显示双画面，推进 6 秒仿真，YOLO 循环约用 16 秒，ArUco 约用 6 秒。

Apple 芯片 Mac 可用 `--device mps` 调用 GPU，`--imgsz 384` 减少推理计算量。`--preview-every 3` 每三个检测帧刷新一次窗口，跟踪仍以 25 Hz 运行。希望窗口刷新更平滑，可把 3 改成 2 或 1。如果远处的小物体容易漏检，可将 `--imgsz` 调回默认值 480。

```sh
.venv/bin/python yolo_follow.py --show --select click --device mps --imgsz 384 --preview-every 3
```

本机用上述配置、`--seed 7 --select leftmost` 自动选择左球，30 秒仿真实测用时 42.6 秒（0.70 倍实时）。750 帧中有 742 帧跟对左球，8 帧丢失停车。实际速度随设备和负载变化。

**如果想让小鸭在场景中走快些**，可调足球速度。足球默认每仿真秒向前走 0.09 米，ArUco 标记的目标移动速率为 0.15–0.20 米/秒。加上 `--target-speed 0.15` 可让足球走得更快，小鸭会根据距离误差调整步速。

**如果想以正常速度观看完整过程**，用 `--select leftmost --seconds 30 --video yolo-run.mp4` 运行并播放生成的文件。即使生成耗时超过 30 秒，录像仍按仿真时间写入 750 帧，以 25 fps 播放 30 秒。录制时每帧都会渲染双画面，要比较窗口性能可先关闭录像。

### 距离与控制

YOLO 以 25 Hz 处理头部相机图像，ByteTrack 用稀疏光流补偿小鸭步态带来的画面位移，并关联连续帧中的检测框。控制器利用已选框的中心计算转向，结合框高、相机焦距与目标已知高度估算距离。`--distance 0.55` 表示期望距离为 0.55 米。换用其他大小的物体时，用 `--object-height` 设置真实高度（米）。高度设得偏大或物体只露出一部分时，距离可能被高估。

要跟随另一类物体，可在 `microduck/yolo_scene.py` 中替换演示物体的几何体或网格，运行时指定对应的 `--target-class` 和 `--object-height`。自训练的 YOLO 检测模型可通过 `--model /path/to/best.pt` 加载。只调整类别参数会改变检测筛选条件，默认仿真场景仍然是两只球。

### 怎么检查是否跟对了

YOLO 的 CSV 每帧记录 `locked_id`（已选 ID）、`visible_ids`（当前可见的同类轨迹）、`seen`（是否看见已选 ID）和速度指令 `v_m_s, w_rad_s`。另一只球可见时，`visible_ids` 仍可能有值。若 `seen=0`，两项速度指令都应为零。`object1_x/y`、`object2_x/y` 分别对应初始左球和右球。`eye_x/y` 是相机的地面坐标，这些世界坐标用于评估。

在 macOS、Python 3.10、CPU、YOLO11n、`--seed 7 --seconds 30 --distance 0.55` 下逐帧对照检测框中心和两个球心的真实投影，得到以下结果。

| 初始选择 | 跟对目标的帧数 | 跟错球的帧数 | 丢失并发出零速指令的帧数 | 3 秒后相机到目标的水平距离平均绝对误差 |
| --- | ---: | ---: | ---: | ---: |
| `--select leftmost` | 748 / 750 | 0 | 2 | 1.3 cm |
| `--select rightmost` | 738 / 750 | 0 | 12 | 5.3 cm |

另外临时将左球移出相机画面 5 帧，右球持续可见。小鸭在这 5 帧都发出零速指令，左球返回后以原 ID 恢复跟随。把左球移出画面 45 帧后，它返回时获得了新的 ID，小鸭保持停车等待重新点选。

## 1. ArUco 标记跟随

安装项目依赖：
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

在项目根目录执行：

```sh
.venv/bin/python aruco_follow.py --show
```

窗口左侧是仿真上帝视角，右侧是小鸭头部相机看到的画面。按 **Q** 或 **Esc** 退出。



## 2. 目录框架

```text
Microduck/
├── aruco_follow.py          # 跟随实验入口：读取命令行参数并启动实验
├── yolo_follow.py           # YOLO + ByteTrack 仿真入口
├── capture_calibration.py   # 标定工具
├── microduck/               # 核心代码
│   ├── __init__.py          
│   ├── config.py            # 图像尺寸、标记 ID、尺寸和控制频率等配置
│   ├── scene.py             # 创建小鸭、相机、ArUco 标记和行走策略
│   ├── target.py            # 控制 ArUco 标记如何移动
│   ├── follower.py          # 识别标记、估计位置、计算跟随速度
│   ├── simulation.py        # 共享仿真步进、保存日志和视频、显示画面
│   ├── yolo_scene.py        # 足球模型与运动轨迹
│   ├── yolo_tracking.py     # YOLO、ByteTrack 和单个实例的选择
│   ├── bytetrack_head.yaml  # 头部相机的 ByteTrack 参数
│   └── yolo_simulation.py   # 点选、估距与跟随
├── tests/
│   ├── test_follower.py     # 控制器基础测试
│   └── test_yolo_tracking.py # 同类目标选择、丢失与重新点选测试
├── vendor/                  # 第三方模型、网格、策略和推理代码
│   ├── alpha_walking.onnx   # 行走策略
│   ├── alpha_stand.onnx     # 站立策略
│   └── microduck_runtime/   # 小鸭模型与策略运行代码
├── requirements.txt         # Python 依赖及版本
├── requirements-yolo.txt    # 额外的 YOLO 跟踪依赖
├── .gitignore               # 不需要提交到 Git 的文件规则
├── .venv/                   # 当前项目的 Python 虚拟环境
├── follow.csv               # 已有的一次实验数据
├── follow.mp4               # 已有的一次实验视频
└── calibration_images/      # 运行拍照工具后自动生成
```

`__pycache__/` 是 Python 自动生成的缓存目录，不需要阅读或修改。


## 3. ArUco 运行逻辑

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

## 4. 常用操作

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

这些测试检查丢标停车、保持距离、转向，以及多目标选择和锁定逻辑。


## 5. 模型和策略来源

项目随附的 MuJoCo 模型、网格、推理代码以及 `alpha_walking`、`alpha_stand` 策略取自 DuckPet 提交 `c200a60454bba35523064b49c7c6730737a2466f` 的运行时副本，保留上游 Apache-2.0 许可证。默认使用模型的位置执行器和公开步态策略。飞特版舵机参数、实机镜头标定和团队自训权重需单独适配。

[模型来源](https://github.com/a125477365/DuckPet/tree/c200a60454bba35523064b49c7c6730737a2466f/third_party/microduck_runtime) · [策略来源](https://huggingface.co/pollen-robotics/microduck-policies)
