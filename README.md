# Microduck 仿真跟随

小鸭可以通过头部相机跟随指定物体（YOLO + ByteTrack），也可以跟随 ArUco 标记。两种模式都通过同一套速度控制器和 ONNX 步态策略驱动 MuJoCo 中的小鸭。


## 环境搭建
```bash
conda create --name microduck python=3.10
conda activate microduck
pip install -r requirements.txt -r requirements-yolo.txt
```
## 目录框架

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

## YOLO + ByteTrack 物体跟随

演示场景中有两只直径 15 cm 的三维足球，沿并排的弯曲轨迹移动。
```sh

python yolo_follow.py --show --select click
```

默认权重为 `yolo11n.pt`。首次运行时 Ultralytics 会查找或下载权重。离线运行可以提前将权重放在项目根目录，或用 `--model /path/to/yolo11n.pt` 指定本地文件。[官方权重](https://huggingface.co/Ultralytics/YOLO11/blob/main/yolo11n.pt)

### 眼前有多个物体，怎么指定跟哪一个？

1. **选类别。** 默认的 `--target-class "sports ball"` 只考虑球。类别可填写当前模型的英文类别名或数字类别编号。
2. **点选具体物体。** 左侧是俯视图，右侧是头部相机画面。点选模式在首次出现候选框时暂停，等你用鼠标左键点击右图中的框。每个框的 `#数字` 是本次运行的 ByteTrack ID。选中的框变绿并显示 `LOCK`，小鸭开始跟随。在右图点击另一个框可换目标。框重叠时，尽量点击目标独占的区域，点击重叠处会选中较小的框。按 **Q** 或 **Esc** 退出。
3. **目标被挡住时看状态栏。** 显示 `LOST - holding` 时，小鸭会在该视觉周期把前进和转向指令归零。同一 ID 再次出现后恢复跟随。如果长时间遮挡导致目标获得新 ID，可以重新点击它。外观相近的物体交叉时，ByteTrack 也可能交换 ID，可通过绿色框确认。重新启动后 ID 会重新分配。[ByteTrack 跟踪说明](https://docs.ultralytics.com/modes/track/)

无窗口运行时，可按首次出现的候选框的位置选球，并保存画面和日志。

```sh
python yolo_follow.py --target-class "sports ball" --select leftmost --seed 7 --seconds 10 --video yolo-run.mp4 --csv yolo-run.csv
```

| 参数 | 选择方式 |
| --- | --- |
| `--select click --show` | 适合明确指定眼前某个物体。先观察候选框，再用鼠标点选。 |
| `--select center` | 默认。首次选择框中心最靠近画面水平中线的实例。 |
| `--select leftmost` / `--select rightmost` | 首次选择最左 / 最右的实例，此后保持同一 ID。 |
| `--track-id 2` | 等待并跟随本次运行的轨迹 2。该 ID 未出现时速度指令为零。 |

```sh
python yolo_follow.py --show --select click --device mps --imgsz 384 --preview-every 3
```

本机用上述配置、`--seed 7 --select leftmost` 自动选择左球，30 秒仿真实测用时 42.6 秒（0.70 倍实时）。750 帧中有 742 帧跟对左球，8 帧丢失停车。实际速度随设备和负载变化。

**如果想让小鸭在场景中走快些**，可调足球速度。足球默认每仿真秒向前走 0.09 米，ArUco 标记的目标移动速率为 0.15–0.20 米/秒。加上 `--target-speed 0.15` 可让足球走得更快，小鸭会根据距离误差调整步速。

**如果想以正常速度观看完整过程**，用 `--select leftmost --seconds 30 --video yolo-run.mp4` 运行并播放生成的文件。即使生成耗时超过 30 秒，录像仍按仿真时间写入 750 帧，以 25 fps 播放 30 秒。录制时每帧都会渲染双画面，要比较窗口性能可先关闭录像。


## ArUco 标记跟随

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


## 常用操作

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


## 模型和策略来源

项目随附的 MuJoCo 模型、网格、推理代码以及 `alpha_walking`、`alpha_stand` 策略取自 DuckPet 提交 `c200a60454bba35523064b49c7c6730737a2466f` 的运行时副本，保留上游 Apache-2.0 许可证。默认使用模型的位置执行器和公开步态策略。飞特版舵机参数、实机镜头标定和团队自训权重需单独适配。

[模型来源](https://github.com/a125477365/DuckPet/tree/c200a60454bba35523064b49c7c6730737a2466f/third_party/microduck_runtime) · [策略来源](https://huggingface.co/pollen-robotics/microduck-policies)
