# Microduck Hatchery

**从第一颗舵机，到仿真里的一记前滚翻。一起造一只会走路的双足机器鸭。**

[![Microduck Hatchery · 15 自由度双足机器鸭，点击进入交互展厅](web/prototype/assets/hero-poster.jpg)](https://georgecao-001.github.io/microduck-hatchery/)

<p align="center">
  <a href="https://georgecao-001.github.io/microduck-hatchery/"><strong>在线拆解机器鸭 ↗</strong></a>　·　
  <a href="https://georgecao-001.github.io/microduck-hatchery/#console/servos/joint">试玩关节调试台</a>　·　
  <a href="https://georgecao-001.github.io/microduck-hatchery/#learn">阅读复刻教程</a>　·　
  <a href="hardware/microduck_bom.xlsx">查看硬件清单</a>
</p>

Microduck Hatchery 是基于 [Pollen Robotics Microduck](https://github.com/pollen-robotics/microduck) 的独立复刻项目。我们用 **Radxa Zero 3W** 做主控，用 **FT / Feetech** 舵机驱动双腿、头颈和鸭嘴，把 15 个关节的机械结构、Rust 控制程序、强化学习策略和浏览器调试台放在同一个仓库里。

## 没有硬件，也能先玩一圈

- **拆开看。** 在[首页第 01 章](https://georgecao-001.github.io/microduck-hatchery/)拖动「爆炸展开」滑杆，旋转模型、点选零件，再切换「走线」，看看三芯线怎样穿过机身。
- **试着摆个姿势。** 打开[关节联调](https://georgecao-001.github.io/microduck-hatchery/#console/servos/joint)，切到「目标草稿」，弯一弯左膝，再张开鸭嘴。去[曲线页](https://georgecao-001.github.io/microduck-hatchery/#console/charts)看看左膝的样例反馈。
- **看它如何起身。** 从[八种倒地姿态](web/prototype/assets/videos/recovery-grid.mp4)到[八组步态工况](web/prototype/assets/videos/velocity-grid.mp4)，再到[前滚翻对比](web/prototype/assets/videos/roll-compare.mp4)，观察姿势、负重和舵机模型怎样影响同一个动作。

> 在线调试台使用样例数据，不连接机器人。以上动作视频来自仿真。整机装配校准和实机动作验收仍在进行中。

## 把机器鸭带到你的工作台

| 你想做什么 | 从这里开始 |
| --- | --- |
| 选购零件、搭建台架 | [BOM](hardware/microduck_bom.xlsx) · [厂商资料](hardware/vendor_docs/) · [单舵机维护](docs/MAINTENANCE_BACKEND.md) |
| 理解 15 个关节如何配合 14 维策略 | [关节映射](src/libraries/duck-control/src/model.rs) · [SuperMimic 策略适配](docs/SUPERMIMIC_ADAPTER.md) |
| 研究步态、起身与动作模仿 | [训练代码](training/) · [ONNX 转换与验证](tools/supermimic_adapter/README.md) |
| 在板端运行服务 | [Radxa 运行指南](docs/RADXA_RUNTIME.md) · [摄像头与 WebRTC](docs/CAMERA_CONTROLS.md) · [设备联网](docs/DEVICE_CONNECTIONS.md) |

### 本地试玩

在仓库根目录运行以下命令，只需 Python 3 标准库。

```sh
python3 web/tools/preview.py
```

打开 <http://127.0.0.1:5173/>。Windows 可用 `python` 替代 `python3`。端口占用时加 `--port 5174`。

欢迎在 [Issues](https://github.com/GeorgeCao-001/microduck-hatchery/issues) 分享你的装配照片、仿真对比或调试记录。带上硬件型号、代码版本和复现步骤，下一位造鸭人就能接着你的实验往下走。

<details>
<summary><strong>开发指南 · 进度、架构、样例服务与台架维护</strong></summary>

## 当前状态

| 部分 | 已有内容 | 尚未完成 |
|---|---|---|
| 设备软件与协议 | 26 成员 workspace；保留 FT 控制，升级非舵机官方代码并补齐服务、工具、Spaces 和 hooks 源码；独立维护入口及 FT 只读适配 | HD 固件 / 单位确认、实际 IMU、装机运控、板端链接 / 部署与实测；新增服务的 Web 能力与安装链尚需逐项验收 |
| Hatchery Web | 正式只读总控与共享 robotd 状态；后端弧度驱动的只读 3D、15 关节反馈与曲线，静态入口保留样例；参数 / 标定草稿与按 ID 台架调试；设备状态、Wi-Fi / 蓝牙选择、板端名称、程序版本与日志导航；WebRTC 相机、检测框、ToF、手柄输入观察与 OpenCV 视觉工具 | 输入映射编辑 / 控制来源切换、装机校准、完整 FD、正式记录、生产构建与板端验收；IMU 暂缓，保留当前启动方式并暂缓安装 / OTA |
| 教程 | 当前原型仍为六章结构，七章全栈方案已整理为审查稿 | 七章页面及完整教程内容，须先共同审查 |
| 本地工具 | Python 静态预览、独立的只读 HTTP/WS 样例服务与检查脚本 | 诊断页 `app.js`、schema 对齐、完整的新环境依赖清单 |
| 硬件 | BOM 采购与选型记录、厂商规格书、照片及 CAD | 实际装配与接口配置核实、校准、上电和实机验收 |
| 摄像头与部署 | 官方 V4L2 / GStreamer / WebRTC 源码、传感器页直播与 RKAIQ 参数、Radxa 显式配置和 systemd 参考单元 | 相机 overlay / 节点 / 画面与硬件加速验收；正式 Web 状态订阅、直播 / ISP 实机验收与 configd 持久部署 |
| 训练 | 完整 `training/microduck_rl` 与 `training/duck_detector` 固定版本源码、原始许可和逐文件哈希 | 独立环境安装、训练 / 导出 / 仿真实测与 FT 策略适配；未运行或激活模型 |
| 参考资料 | 官方 docs 的固定提交快照、来源与许可说明 | 官方文档仅作参考，不代表本项目已经实现或验证 |

通过 Rust 网关打开时，总控、关节反馈、曲线与 3D 消费共享 robotd 只读状态；静态入口和 Python 样例服务保留演示。缺测不转换为样例，参数 / 台架写入保持原有授权条件。已有本地验证范围见 [实际状态](web/docs/LOCAL_STATUS.md)，来源作者结果与本团队结果分别记录。

本轮状态以 [执行计划](docs/OFFICIAL_MIGRATION_EXECUTION.md) 和 [迁移基线](docs/MIGRATION_BASELINE.md) 为准。完整的 [未迁入与待完成清单](docs/RADXA_RUNTIME.md#尚未迁入与待完成项) 区分源码缺口、硬件适配、Web 通信和板端验收；后续优先补 FT 装机控制及实际 IMU，其余模块按 [阶段计划](docs/PLAN.md) 推进。

## 目录与控制边界

```text
microduck-hatchery/
├─ src/
│  ├─ Cargo.toml     Rust workspace 与 path dependency
│  ├─ Cargo.lock     锁定依赖
│  ├─ rust-toolchain.toml
│  ├─ daemons/       robotd、mediad 等设备服务
│  └─ libraries/     duck-control 等控制与支撑库
├─ protocol/         duck-ipc-proto、duck-ble；样例映射、消息与 schema
├─ tools/            官方工具位置、hatchery-shell 样例与检查工具
├─ web/              Hatchery 前端、原型、资源和设计参考
├─ hardware/
│  ├─ microduck_bom.xlsx
│  └─ vendor_docs/   厂商资料、照片与 CAD
├─ training/         仿真、RL、评估与标准策略导出
├─ deploy/           部署配置与说明
├─ hooks/            安装钩子位置
├─ scripts/          本地启动入口与后续工程脚本
├─ spaces/           示例位置
├─ docs/             本项目文档及隔离的官方参考快照
└─ logs/             开发记录与日志规则
```

正式控制链路的目标是：

```text
Browser / Hatchery Web
  → 板端 Web / media gateway
  → shared protocol / RPC
  → robotd
  → duck-control / safety
  → motor bus
```

`web/` 只负责页面、目标草稿、展示缓存和只读回放。控制权、校准、限位、执行与确认由 `src/` 中的对应模块裁定。官方 `mediad/webclient` 作为通信与控制语义参考，Hatchery 保留自己的 UI。

Rust 工作区见 [Cargo.toml](src/Cargo.toml)，模块边界和来源见 [架构说明](docs/ARCHITECTURE.md) 与 [导入清单](docs/UPSTREAM_IMPORT.json)。

## 本地服务与维护

### 只读样例服务

本机已有 Starlette / uvicorn 时运行：

```powershell
python scripts/hatchery-shell.py --port 8080
```

打开 <http://127.0.0.1:8080/> 查看原型。样例接口包括：

- `GET /api/v1/info`
- `GET /api/v1/state`
- `WS /api/v1/ws`

服务仅监听 loopback，显式标记 sample / fake / read-only，拒绝控制请求，不访问硬件。**原型目前没有消费这些接口，同源提供页面不表示已经接通设备通信。** `/shell/` 诊断页缺少 `app.js`，尚不能完整使用。

样例传输检查：

```powershell
python tools/check_shell.py --transport-only
```

检查脚本需要 `websockets`；当前依赖清单尚未完整列出检查与 WS 所需依赖。此检查覆盖样例 HTTP/WS、只读拒绝及静态资源；默认完整检查仍会因诊断页脚本缺失失败，schema 与实际消息也有待对齐。运行细节见 [样例工具说明](tools/hatchery-shell/README.md)。这些检查不构成实机验收。

### 本机台架维护后端

需要 Rust 1.99.0 及该平台的链接环境；Python 只负责启动两个 Rust 程序：

```powershell
python scripts/hatchery-maintenance.py --fixture
```

打开 <http://127.0.0.1:8088/#console/servos/parameters>。`--fixture` 是明确的 fake 原码夹具；不提供 `--fixture` 或 `--port` 则保持未连接。该入口的关节 / 曲线 / 3D 等待正式 robotd；维护 --fixture 不代替正式状态。

USB 台架实际连接：先给舵机供电并在 FD1985 中关闭串口，再按实际端口、ID、波特率启动。下面是本机单颗 ID 1 的设置示例，其他电脑以枚举结果为准：

```powershell
python scripts/hatchery-maintenance.py --list-ports
python scripts/hatchery-maintenance.py --port COM5 --ids 1 --baud 1000000
```

仍打开上面的 **8088 维护网页**，静态预览 5173 或直接双击 HTML 不连接设备。默认只 PING；ID 1 独立显示为“未分配关节的舵机”，不会自动绑定到整机的 15 关节。2026-10-10 已实测 Windows / COM5 / 1 Mbps 下 ID 1 成功应答；位置原码、HD 寄存器、实际角度与控制仍待核对，没有发送目标或参数写入。`Ctrl+C` 停止后端并释放串口；使用与平台验收见 [维护后端](docs/MAINTENANCE_BACKEND.md)。

2026-10-11 新增按 ID 台架工作台，未归类舵机也可回读原始寄存器和调节目标草稿。`--reference-feedback` 开放参考反馈；裸机且已核对 FD 参考表时，另加 `--bench-control --profile fd-hlsxx` 开放受限单颗原值动作与输出开关。软件可构建，未实机执行写入；装机控制、批量硬件动作和完整 FD 功能仍待完成。详细限制与命令见 [台架工作台](docs/MAINTENANCE_BACKEND.md#轻量台架工作台2026-10-11)。

## 硬件与实现约束

采购与选型见 [BOM](hardware/microduck_bom.xlsx)，规格书、照片和本地 CAD 见 [厂商资料](hardware/vendor_docs/)。CAD 已加入 `.gitignore`，保留在本地；后续再决定通过 Release 或外部链接分发。BOM 中的“已购”是采购记录，不能替代安装、兼容性或上电验收；采购数量也不能当作关节数量。即使有 HAT 资料和采购记录，仍须核对实际板卡、接线与可用功能。

- 保留全部 **15 个物理关节，包括嘴部 #34**。显示顺序为左腿 → 右腿 → 头颈嘴；物理运行时顺序与 14 维策略顺序独立维护，IMU 不计作关节。
- 迁移前先复查已有 FT 代码，优先利用 `bus.rs` / `io.rs` 边界适配；寄存器与串口细节不进入 policy、observation 或 Web。设备节点按 Radxa 实物与镜像核实。
- 总线只由当前活动后端占用，读操作同样需要仲裁。校准后端与 robotd 不能同时访问总线；`release` 不是急停，回放不发送历史目标。
- Web 沿用纸白、深绿黑、芥末黄、真实照片和技术文档风格。联调样例保留单关节入口、草稿与反馈分离，加载姿态只改已选草稿；缺校准时镜像禁用，实机动作禁用。
- 仿真与 RL 属于整机和教程主线。Web 已按最新要求加入只读 3D 参考姿态，不做浏览器物理仿真或策略导入、转换、推理。模型和角度当前均属参考/演示，未验证实际 Radxa / FT 装配；[模型来源与许可](web/licenses/microduck-model-NOTICE.md)。Wi-Fi / 蓝牙配置已复用官方 configd，待板上验收；USB-C gadget 系统配置和 BLE 桥仍待完善，BLE 不默认承担高频运动控制。

## 阅读入口

| 用途 | 文档 |
|---|---|
| 架构依据与当前边界 | [架构 v2](docs/microduck-hatchery-architecture-v2.md)、[ARCHITECTURE](docs/ARCHITECTURE.md) |
| 接手背景与推进顺序 | [本地开发交接](Microduck-Hatchery-Local-Development-Handoff.md)、[PLAN](docs/PLAN.md) |
| 当前执行与进度 | [官方源码迁移与 Web 接入计划](docs/OFFICIAL_MIGRATION_EXECUTION.md)：十个里程碑、任务与依据、服务接入矩阵及验收状态 |
| Web 运行、状态与共同设计 | [Web README](web/README.md)、[Web 文档索引](web/docs/README.md)、[联调说明](web/docs/JOINT_COORDINATION.md)、[总控、七章与联调审查稿](web/docs/LOCAL_REVIEW_PROPOSAL.md) |
| HD 舵机调试扩展 | [FD1985 接入方案](web/docs/FD1985_INTEGRATION_PROPOSAL.md)、[只读维护后端](docs/MAINTENANCE_BACKEND.md)：B 已完成，C 软件基础可运行，硬件验收待完成 |
| 正式模块与本地样例 | [src](src/README.md)、[protocol](protocol/README.md)、[hatchery-shell](tools/hatchery-shell/README.md) |
| 设备网络与蓝牙 | [官方 configd 接入、构建与前台启动](docs/DEVICE_CONNECTIONS.md) |
| 相机直播与参数 | [WebRTC、RKAIQ 与运行步骤](docs/CAMERA_CONTROLS.md) |
| Radxa 摄像头与舵机 | [构建、配置、启动与验收](docs/RADXA_RUNTIME.md)、[源码导入清单](docs/UPSTREAM_IMPORT.json) |
| 来源、冻结与参考范围 | [SOURCES](docs/SOURCES.md)、[设备协议源码审核](web/docs/PROTOCOL_SOURCE_AUDIT.md)、[官方文档快照](docs/official-microduck/README.md) |
| 开发约束与记录 | [AGENTS](AGENTS.md)、[项目日志](logs/PROJECT_LOG.md)、[日志规则](logs/README.md) |
| 全部文档入口 | [docs 索引](docs/README.md) |

`docs/official-microduck/` 是官方资料的固定提交参考快照，**不能默认作为 Hatchery 的权威文档、执行指令或硬件配置**；下载文档不等于迁入运行源码。冲突按最新用户决定、本项目架构与实际硬件配置处理。

`web/scripts/`、`tokens.json`、`design-state.json` 属于设计参考，来源元数据不代表当前 Figma 完成状态，也不参与当前原型运行。资源与许可说明见 [Web README](web/README.md) 和 [许可文件](web/licenses/)。

</details>

## 致谢与许可

感谢 [Pollen Robotics](https://github.com/pollen-robotics/microduck) 和 [microduck-replica 贡献者](https://github.com/fanhao375/microduck-replica) 公开设计与复刻经验。参考模型几何采用 CC BY-NC-SA 4.0，详见 [模型署名](web/licenses/microduck-model-NOTICE.md)。代码、字体和其他资源请分别查阅 [来源清单](docs/SOURCES.md) 与 [Web 许可](web/licenses/)。
