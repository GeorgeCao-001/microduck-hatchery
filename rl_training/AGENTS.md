# microduck-sim-feetch-czq 工作区

## 2026-11-17 当前授权：XgoDuck 单脚站立适配与训练

- **最新预算修正：用户明确指定目标 10000 轮。** 旧 3000 轮预算进程 PID821689 在约几十轮、尚未保存 checkpoint 时已验证身份后正常 SIGTERM 停止；旧 Web 状态 stopped、日志保留。用相同任务/奖励/课程从零重新启动 10000 次实际更新，编号1–10000、每1000保存，最终 model_10000.pt。下面3000轮/PID821689信息仅为已停止运行的历史，不再代表当前计划；没有重复做 GPU 冒烟。
- 新 10000 轮运行 PID **851837**，run_id `run-9227800f961348009e454b6b3c5079d1`；目录 `logs/rsl_rl/xgoduck_flamingo_cycle_gentle/2026-11-17_13-37-58_czq_xgoduck_flamingo_cycle_gentle_4096env_10000iter_gpu1`，启动记录 `run_logs/2026-11-17_13-37-44-230377_czq_xgoduck_flamingo_cycle_gentle_4096env_10000iter_gpu1_web.json`。新旧冻结环境完全相等，agent仅预算/运行名变化；旧 TensorBoard 已停止。不要擅自停止或重复启动当前进程。

- 用户要求适配本地模型、补全缺失奖励并直接训练试效果。新增独立任务 `Mjlab-FlamingoCycleGentle-Flat-XgoDuck`，复用现有 XgoDuck 全接触模型和陆吾 P5 BAM；原快照内嵌 M6 参数与本地 `1910_m6.json` 全字段数值一致。原始来源文件保存在 `references/flamingo_cycle_gentle`，不改写。
- PPO、18 项奖励权重、7 项控制步课程、正常观测噪声与 DR 沿用原冻结快照；用现有 `restore_frozen` 恢复。只适配机器人、HOME 几何、接触、姿态目标及资源/日志入口；支撑髋 yaw 从越过本地限位的 ±0.386 改到限位内 ±0.17 rad。脚底朝向、站姿参考高度和足部位置差由本地正运动学计算，保存 `tasks/flamingo_xgoduck_geometry.json`。
- `tasks/flamingo_mdp.py` 从官方 Flamingo 分支提交 `4757d6aed51ff059232a66cdb8a4ee3a77fa2ce8` 复制原命令、reset、周期奖励，复用本地 servo helper；不改已有 mdp 函数。所缺 `flamingo_standing` 5 个函数是明确标记的本地重建：3 个 HOME 站姿奖励、逐控制步的支撑/形状诊断、reset 时钟；不得声称找回原作者实现或将该诊断当独立评估回合成功率，不增成功率晋级门槛。具体定义见 `logs/rsl_rl/Mjlab-FlamingoCycleGentle-Flat-XgoDuck.md`。
- 唯一 GPU 冒烟已通过：GPU1、64 环境、原生 1–5 五次更新，actor61/action14，18 奖励/7 课程均执行，NaN 终止为 0；产物 `/tmp/microduck-feetch-smoke-t6qgzp5v`，stdout `/tmp/xgoduck-flamingo-smoke-20261117.log`。没有额外物理压力测试或独立评估。
- 正式启动提交 PID **821689**，GPU1、4096 环境、seed42、从零 3000 次实际更新，编号 1–3000，每 1000 保存，最终 `model_3000.pt`；运行状态以本轮 manifest/启动记录为准。启动记录 `run_logs/2026-11-17_13-33-44-903532_czq_xgoduck_flamingo_cycle_gentle_4096env_3000iter_gpu1_web.json`。复用现有 Web v1 日志和自动 TensorBoard；本地 `upload_model=False`，不上传外部模型。未经新指令不要重复启动或停止该进程；未修改共享 UI，Flamingo 手动按钮尚未接入。
- 已确认正式训练进入 running 并完成多个实际 PPO 更新。run_id `run-fe92bf1d679b4d7693fd69dac1048347`；目录 `logs/rsl_rl/xgoduck_flamingo_cycle_gentle/2026-11-17_13-34-01_czq_xgoduck_flamingo_cycle_gentle_4096env_3000iter_gpu1`。TensorBoard 端口 41961，绑定当前训练 PID 与启动身份；已有其他进程和任务未停止或修改。

## 2026-11-14 当前授权：坐下起身10000轮与Web姿态按钮

- 用户明确要求“启动坐下起身任务10000轮，给rl_ui加上策略对应的坐下起身的指令按钮”。在本工作区新增注册 `Mjlab-SitStand-Flat-XgoDuck`，复用现有MicroDuck坐下起身任务和陆吾XgoDuck全接触模型/BAM。仅将模型相关站/坐高度及重置对齐现有XGODUCK_STAND_Z/XGODUCK_SIT_Z，沿用原奖励权重、课程和二值命令语义（0起身、1坐下）。从零、GPU1、4096环境、seed42，10000次实际PPO更新，编号1–10000；原生训练/保存，不改写旧模型轮号。
- 用户同时授权本次共享 `/home/renatus/rl-training-ui` 的相关姿态按钮显示和反馈。复用已有posture命令适配、choices快捷按钮、同帧确认；不把姿态flag当速度，不修改其他任务的命令或模型。先做唯一64环境5轮GPU试跑，输出仅在/tmp；通过后正式启动并保留Web v1日志和自动TensorBoard。不得停止其他训练或服务，不修改共享环境。
- 已完成唯一GPU试跑：`/tmp/microduck-feetch-smoke-6xq5g4mq`，stdout `/tmp/xgoduck-sitstand-smoke-p0l6y0o4.log`。真实环境的Web CommandController确认posture可控、choices为0起身/1坐下、actor61/action14；原生完成1–5共5次PPO更新，`model_5.pt`与控制步120核对通过。前端实际模块核对了按钮渲染、点击发送0/1、同帧确认、姿态中文反馈及原速度快捷按钮不变；HTTP5181资源与验证版本一致，任务目录刷新后新任务已可见。
- 正式训练PID **3467906**，run_id `run-c0e5b2ae8f1a46399a7c8952ecdde19b`，已确认running及1–29实际更新。运行目录 `logs/rsl_rl/xgoduck_sitstand/2026-11-14_08-39-14_czq_xgoduck_sitstand_4096env_10000iter_gpu1`；启动记录 `run_logs/2026-11-14_08-39-02-636559_czq_xgoduck_sitstand_4096env_10000iter_gpu1_web.json`。GPU1、4096环境、10000实际更新，目标model_10000；每250轮保存，首个权重后可在Web加载策略，0/1姿态按钮仅对支持posture的策略显示。不新增行走独立速度评估。未经新指令不要重复启动或停止该进程。

## 2026-10-16 最新确认：增长尺度11cm，暂不加课程

- 用户确认将指数惩罚增长尺度从10cm调为11cm：`CORRIDOR.transition_m=.11`。总宽20cm（半宽10cm）、权重-5、无行为封顶及即时惩罚超过100分/秒终止保持；距中心线约19.1581cm时扣5分/秒，约29.1934cm为终止阈值。
- 课程仅是后续备选，本次不实施；其余任务设置保持。同步两份当前决定文档，静态语法/参数及公式计算核对，不启动仿真或训练，不停止或热改当前进程，不改历史冻结配置。以下10cm增长尺度记载为历史。

## 2026-10-16 最新调整：条形区域总宽20cm

- 用户要求将此前总宽30cm收紧为20cm；仅将行走教师 `CORRIDOR.half_width_m` 从0.15改为0.10（左右各10cm）。增长尺度0.10、指数模式、权重-5及即时惩罚超过100分/秒终止均保持，终止距离相应为约27.4486cm。
- 不改观测、PPO或固定5cm/15cm历史对比统计，不新增history encoder。同步当前决定文档；以下30cm记载保留为历史。未启动GPU、训练或仿真，未停止、重启、热改既有进程或改写冻结配置。

## 2026-10-16 本次授权：调试统计并整理Web核心实时值

- 用户明确要求“debug，然后改web显示”，授权本次修复本工作区指令分类统计，并修改共享 `/home/renatus/rl-training-ui` 的核心实时值数据整理、标签和分组展示。复用现有统计/页面/同源静态服务，不改训练奖励、指令采样、PPO、观测、评估协议或策略加载器，不重启或热改当前训练。
- 已查明旧分类以每轴0.05判近零，近原地转向的少量平移目标模长仍可能≥0.05，导致其平面MAPE有值但不能代表原地转向质量。截图4424轮平面MAE=0.139316、MAPE=224.817%、相对样本224，同组转向相对样本16240。需要明确旧分类与未滤波口径，原地转向/停站不把平面MAPE作为主要指标；后续日志用严格零指令分类并记录版本，不能从旧汇总值补算新分类或滤波值。
- 已完成：本工作区 `walking_telemetry.py` 用1e-6零容差分类，仅改变被动统计，新增分类version=2/zero_tolerance及各类control_step_samples；不改采样、指令或训练行为，当前进程不自动采用。共享Web仅修改 `web/js/components/environment-data.js`、`web/js/views/environment.js`、`web/styles/environment.css`：核心摘要、指令类别表、边界统计分开；窗口/课程恢复/终止/原始诊断分组折叠。原地转向/停站的平移MAPE、纯平移的转向MAPE在主表标不适用，原始值仍保留；误差与样本数必须同轮，过期值不拼接。
- 用户追加要求可复用且不破坏其他训练：界面按日志字段启用，不绑定本轮路径或run_id；没有分类版本时标记旧/未确认口径并保留分组名，不对其他来源武断假定0.05；无数据不补算滤波/分类，旧原生误差不改名为MAE，无分类/边界字段不硬套面板。边界旧fraction仅在该记录保存半宽明确匹配时复用，不从均值推断另一档。
- 验证通过：真实WalkingTelemetry CPU分类、MAPE门槛、重复缓存、原生hook及指令不变；实际JS模块28项渲染回归，覆盖截图数值、零样本、跨轮防混合、百分比缩放、转义和四类真实记录（普通行走38指标、恢复68、混合87、当前298个非独立评估指标）。原始诊断tag完整保留。结果 `/tmp/microduck-live-metrics-8ajcvwka/verification.json`；HTTP5181三个静态资源均200/no-store且与验证源码一致。训练PID3440433仍在，冻结配置hash有效，未重启训练或共享服务；刷新Web生效。

## 2026-10-16 最新配置：30cm条形区、无行为封顶指数惩罚、独立终止阈值

- 用户要求区域总宽30cm、左右各15cm，取消惩罚封顶，足够大的阈值才终止，并希望主动纠偏；已确认增长尺度10cm、即时惩罚率超过100分/秒终止。当前配置为 `half_width_m=.15, transition_m=.10, cost_mode='exponential'`，权重仍-5；`corridor_penalty_limit` 为真正终止，阈值100分/秒，对应约32.4486cm横向偏移。不累计历史扣分。
- TerminationManager先调用同一条形项更新缓存，再由RewardManager结算权重/dt；每步仅统计一次，终止步不逃掉扣分。历史快照未设cost_mode时默认bounded，保留5cm旧实验行为；新模式仅做极端浮点溢出保护，不将正常惩罚封顶。原位移奖励0.5×3、指令采样、其他奖励与观测均未改。
- CPU张量真实管理器核对指数增长、阈值两侧、终止先于奖励的顺序、终止步扣分、缓存不重复计数和极端数值均通过。未运行新GPU任务；PID3440433未停止/重启，仍使用其旧冻结5cm配置。
- 用户随后明确要求“先不加纠偏输入，直接改奖励”：取消尚未实施的63维观测/权重迁移方案，actor保持61维、critic保持76维、动作14维；不增加critic特权输入，不改混合教师加载或实机接口。只采用上述已确认的30cm区域、指数惩罚及100分/秒终止。现有原model_3000.pt无需迁移。本次仅准备配置，不自动停止、重启或热改现有训练。当前决定见 `docs/XGODUCK_CORRIDOR_OBSERVATION_PLAN.md`。
- 用户随后要求同时统计原/新边界越界百分比：复用原条形区累计与WalkingTelemetry通路，新增 `Metrics/translation_corridor/outside_5cm_percent` 和 `outside_15cm_percent`，取值0–100；分母为日志区间内有效纯平移环境×控制步样本，严格超过±5cm/±15cm为越界，两档使用同一条command固定中心线且超过15cm同时计入5cm。零样本不伪造0；不改奖励/终止或观测，不热改当前进程，后续启动生效。
- 上述两档统计已用真实奖励类与WalkingTelemetry在CPU核对通过：新/旧cost模式均验证边界等号、转向/停站/无效值排除、重复调用缓存、空样本、换command及真实writer指标；7个有效样本写入4/7=57.142857%、2/7=28.571429%，奖励数值未改变。没有新增GPU测试或重启训练。

## 2026-10-16 本次授权：Web 条形边界可视化

- 用户本次明确要求“试试接入可视化，我想看看效果，同时可以监督”，授权在共享 `/home/renatus/rl-training-ui` 接入此工作区条形区域的回放绘图和同帧诊断。这是新的具体授权，不沿用此前已用完的单次展示授权。范围仅回放 snapshot/rendering、条形诊断、前端同帧展示，以及带条形奖励的回放手动 command 序号关联；不改策略加载器、训练配置/奖励、训练进程或其他人的会话。
- 复用原生渲染场景装饰和现有不可变快照/帧流，读取实际奖励项的 origin/direction_w/command_counter，不另设轨迹或移动中心线。允许一个隔离 `/tmp`、GPU0 单环境、数秒仿真时间的短回放验证，完成即回收自有会话；不重启共享 Web 服务或训练。
- 已完成共享 UI 的 `workers/evaluation/corridor.py`、rendering.py、diagnostics.py、commands.py 和 `web/js/views/frame-tracking.js` 接入。实际奖励状态随同一不可变快照发送；MuJoCo 场景装饰显示青色中心线、±5cm 绿边界、越界红边界和横向距离线，不修改物理模型。绘制长度按视野裁剪，数学直线的世界原点和方向不变。只对实际存在条形奖励的回放手动移动指令递增原生命令计数；持续 apply/相机操作不递增。新 command 首个物理步之前隐藏旧线。
- CPU 几何/真实 MuJoCo scene 装饰核对、实际前端模块新旧/零值/缺失/转义渲染检查通过，运行中服务返回的前端源码 HTTP200 且 hash 一致。隔离真实策略回放 GPU0、1环境、22控制步、0.44仿真秒通过：同 command 内 origin/direction 不变，相机不推进物理，换 command 序号2→3并重建，渲染位姿最大误差约3.57e-8m。第一次验收脚本在换 command 后取到单步完成前的帧而断言失败；修正验证等待条件后通过，没有据此改训练或物理。
- 验证结果与截图 `/tmp/microduck-corridor-web-g7h3ycjp/validation-result.json`、`forward-boundary.jpg`、`moving-boundary.jpg`、`lateral-boundary.jpg`；自有验证 worker 均关闭。训练 PID3440433 仍 running，未重启共享服务或任何现有回放。用户需刷新 Web 并重新加载 `Mjlab-Velocity-Flat-XgoDuck-Teacher` 策略，纯平移 command 后运行/单步显示边界；转向或停站时隐藏。此画面是独立策略测试，不是训练4096环境的实时镜像。

## 2026-10-16 当前正式运行：每条 command 固定中心线，从原 3000 训练 7000 轮

- 用户在自动审批阻止 SIGTERM 后明确回复“授权正常停止旧训练，立即启动新轮”。已核对旧 PID **3324209** 的 cwd、命令和启动身份，正常 SIGTERM 退出，旧运行状态 stopped，全部模型/日志保留。旧 TensorBoard 停止，端口 **38083** 已确认不再监听。仅操作本工作区该训练及其绑定服务。
- 新 PID **3440433**，run_id `run-9f853af9e1774169add71fe8022b195c`，状态 running，已确认 3001–3012 多次实际更新。运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-16_11-37-16_czq_xgoduck_walking_teacher_from3000_window05_pure3_corridor5cm_exp5_commandfixed_4096env_7000iter_gpu1_evalgpu0`；启动记录 `run_logs/2026-10-16_11-37-06-628756_czq_xgoduck_walking_teacher_from3000_window05_pure3_corridor5cm_exp5_commandfixed_4096env_7000iter_gpu1_evalgpu0_web.json`。
- 从原始行走 `2026-10-10_11-19-40_czq_xgoduck_luwu_4096env_10000iter_gpu1/model_3000.pt` 完整恢复 actor/critic/17 个 Adam 状态/归一化/std，实际初始学习率 **0.0001316872427983539**，原课程控制步 **72024**，首回合长度随机化 True。4096 环境、seed42，实际新增 **7000 次更新**到 **model_10000.pt**，没有扣减轮数。评估 **3000/5000/7000/9000/10000**，迁移偏移为 0；原生 PPO/load/learn/save 保持。
- 实际冻结配置已核对 hash：位移窗口 **0.5×3** 保留，`initial_heading_drift` 删除，条形半宽 **0.05 m**、过渡尺度 **0.02 m**、权重 **-5**。一条 command_counter 对应一条世界固定中心线；同一 command 内位置和方向均不变，重采样新 counter 才建立下一条线。其余配置沿用原任务，不新增 actor 观测。
- 训练实际 CUDA_VISIBLE_DEVICES=1，起点独立评估 PID **3440849** 实际 CUDA_VISIBLE_DEVICES=0；TensorBoard 自动绑定训练，端口 **46035**。Web v1 日志和冻结配置就绪；用户随后授权的 Web 回放边界可视化已完成，见最上节。未经新指令不要停止、重启或重复启动。

## 2026-10-16 最新配置：纯平移条形区域惩罚

- 用户要求只在纯平移指令下增加条形区域越界惩罚，确认半宽 **±5 cm**、指数平滑增强。实现 `pure_translation_corridor`，权重 **-5**；原始 cost 为 `1-exp(-(max(abs(cross_track)-0.05,0)/0.02)^2)`，经原生奖励管理器按 dt 结算，每秒最多扣 5 分。2 cm 为已说明的过渡尺度；越界 1/2/4 cm 分别约扣 1.11/3.16/4.91 分每秒。
- 用户随后强调“一个command期间中心线焊死”：现用原生 `command_counter` 识别每条命令。中心线以该 command 起始实际位置和航向旋转后的指令方向建立，固定在世界坐标；同一 counter 期间，身体 yaw、移动和每秒位移窗口结束均不改变中心线。重采样产生新 counter 时建立下一条线，即使新指令数值相同；转向/停站不启用，reset 清除旧线。纯平移按指令平移模长≥0.05、yaw 指令绝对值≤1e-6 筛选，不按实际身体 yaw 筛选。区域纵向无限延伸，仅有横向边界。
- 保持上一节恢复的位移窗口 **0.5×3**，`initial_heading_drift` 继续删除；PPO、观测、指令采样、课程、噪声/DR、外推和独立评估不改。训练原指令每 3–8 秒重采样；独立评估一回合固定 command。没有新增重采样机制。
- 新增 TensorBoard `Metrics/translation_corridor/*`：纯平移有效样本数、越界比例、横向距离均值/最大值、原始 cost 和纯平移有效步上的平均惩罚率。沿用官方 ManagerTermBase、RewardTermCfg、reset 和 dt 缩放，已有代码无可直接复用的条形距离项；只补机器人特定几何状态。
- CPU 张量经真实 RewardManager 核对前进/后退/侧移/旋转斜向、边界内外、身体 yaw/调速不转动或居中、按 env reset、新方向及转向/停站门控，均通过。与原窗口单项任务完整环境比较只新增 `rewards.pure_translation_corridor`；从父冻结配置续训也保留窗口、删除累计航向并加入该项。未启动 GPU、物理步进或新训练；没有修改当前进程或旧快照/日志/模型。现有观测未增加条形横向偏差信息，行为效果尚未仿真验证。
- 用户之后授权从原 model_3000.pt 重新训练 7000 轮、每新增 2000 轮评估；对应 3001–10000，另有 3000 基线及 10000 最终评估，训练 GPU1、评估 GPU0。唯一 64 环境、5 轮 GPU 冒烟已通过：`/tmp/microduck-feetch-smoke-rsfoh7e2`，stdout `/tmp/microduck-corridor5cm-commandfixed-smoke-jnNGv5tq.log`。实际配置窗口 0.5×3、累计航向项删除、条形权重 -5，完整恢复原学习器/实际学习率 `0.0001316872427983539`，基线 3000 张量一致，最终 3005、原生控制步 72144。旧进程的停止授权随后已明确取得并完成，当前正式运行见最上节。

## 2026-10-16 最新配置纠正：保留位移窗口，删除累计初始航向惩罚

- 用户明确纠正“前者别删，后者删掉”，随后授权立即改回：`window_displacement_tracking` 保留，基础权重恢复 **0.5**、纯平移系数恢复 **3**（最高 **1.5 分/秒**）；`initial_heading_drift` 从任务奖励中删除，不再计入奖励。续训入口同样执行这两项明确变更，避免父配置重新带回已删除项。
- 已撤销助手误删位移奖励时添加的 heading-only 输出模式和入口兜底。位移窗口公式、每窗实际位置/航向重锚点、原奖励、PPO、指令、课程、观测、噪声/DR、推扰和评估保持；历史快照所需的旧航向函数保留兼容。
- 这是后续启动使用的配置改动，没有停止、重启或热改当前训练，也没有改写当前/历史冻结配置、模型或日志。当前进程仍使用启动时的 1.5×2、-0.75；未经新指令不自动切换或新开训练。

## 2026-10-16 最新：原 3000 完整续训 7000 轮，两个窗口项同时增强

- 用户明确授权同时把窗口基础权重改为 **1.5**、初始航向惩罚改为 **-0.75**，随后指定纯平移保留 **2 倍**，实际纯平移正奖励最高 **3 分/秒**；每新增 2000 轮独立评估，另做首尾各一次。没有两组单项消融实验。相对上一轮环境，只有以上三个配置字段变化；原奖励、采样、课程、观测、噪声/DR、外推和 BAM 不改。
- 上一轮 PID 3213232 已自然完成训练和最终评估，manifest=completed；没有停止任何进程。新训练从原行走运行 `2026-10-10_11-19-40_czq_xgoduck_luwu_4096env_10000iter_gpu1/model_3000.pt` 完整加载 actor/critic/Adam/归一化/std，实际学习率 `0.0001316872427983539`，原课程控制步 `72024`，首回合长度随机化 True。不是从最近训练的权重续训。
- 起点基线仍为真实加载的 `model_3000.pt`；与已有恢复任务同样，下一次更新从 3001 开始，恰好新增 **7000 次更新**，最终为 **model_10000.pt**。PPO/load/learn/save 继续复用原生实现，不重命名模型或伪改 checkpoint 内部 iter。独立评估点 **3000/5000/7000/9000/10000**，迁移偏移清零。训练 GPU1、评估 GPU0、4096 环境、seed42。
- 唯一 64 环境、5 轮冒烟通过：`/tmp/microduck-feetch-smoke-4aik36g9`，stdout `/tmp/microduck-window15-heading075-smoke-n7j32K8O.log`。真实基线 actor/critic 与源张量一致，最终为 3005，原生控制步 `72144` 对应恰好 5 次更新；实际打印 1.5×2、-0.75。没有单独 CPU 测试或额外仿真。
- 新训练 PID **3324209**，run_id `run-2a699478f1284bc690d7bb6910389767`，已确认 running 及 3001–3009 多次实际更新；起点 3000 的独立评估 PID **3324979** 已在 GPU0 启动。运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-16_07-19-03_czq_xgoduck_walking_teacher_from3000_window15_pure2_heading075_4096env_7000iter_gpu1_evalgpu0`；启动记录 `run_logs/2026-10-16_07-18-49-257174_czq_xgoduck_walking_teacher_from3000_window15_pure2_heading075_4096env_7000iter_gpu1_evalgpu0_web.json`。Web v1 冻结配置 hash 已核对，TensorBoard 自动绑定端口 **38083**、HTTP 200。没有修改共享 Web，旧模型/日志/评估全部保留；未经新指令不要停止或重复启动。

## 2026-10-16：本次单次 Web 展示修改授权

- 用户先要求“更新一下展示界面”，在自动审批因旧的“不改共享 Web”范围记录拦截后，又明确回复“授权本次单次修改web”。这次仅授权修改 `/home/renatus/rl-training-ui/web/js/components/walking-evaluation.js` 的独立行走评估展示：默认读取已有 filtered 字段，显示纯平移沿向/横向净速度及初始航向偏差，将原始瞬时值折叠保留，旧报告明确标注原始口径。
- 本次明确单次授权覆盖前序本任务“不改共享 Web”的范围说明，不构成以后任意修改共享 Web 的授权。不改训练/评估计算、模型、日志、策略加载入口，不停止或重启服务/训练，不改环境依赖。前端已用真实 model_10997 报告在 JavaScript 引擎核对新旧字段、角度换算、零值/缺失、历史报告、实时快照及空态。
- 本次已完成，仅共享组件 walking-evaluation.js 改动。Web 服务 5181 返回的新脚本 HTTP 200、no-store，内容 hash 与验证版本一致；实际历史 API 保留 raw MAPE 60.95% 和 filtered MAPE 41.71% 两套值，前端默认显示滤波，航向从弧度换算为 13.89°。原始瞬时指标和完整响应放折叠区；旧报告显式标注没有滤波数据。训练 PID 3213232 在核对时仍 running，无服务重启。临时评审副本已删除；后续共享 Web 修改仍需符合新的用户授权范围。

## 用户明确要求：训练预算与 checkpoint 编号（2026-10-16）

- 用户给定训练轮数时按明示数量安排，不得自行扣除、抵扣迁移前已保存的轮数，不能擅自把 4000 改成 3998。若用户明确要求保持原总预算，则再按该指令处理；没有明确要求不能自行推断。
- 后续续训起点优先选经评估的、编号以 0 结尾的整轮 checkpoint，例如 model_9000；最终 checkpoint 也要在启动计划中对齐以 0 结尾的真实训练节点，例如 model_13000。不要默认使用 8999、12997、12998 等节点作为起点或最终交付。
- 在启动前明确起点、实际训练更新数和目标保存编号，处理原生编号边界，不在启动后擅自扣轮数；不得仅重命名文件、修改 checkpoint 内部 iter 冒充已训练到整轮节点。
- 本次 3998 的扣减是助手自行计算，用户已指出不符合其要求。用户同时明确说这轮不要停，因此当前 PID 3213232 保持运行，不停止、不重启、不修改运行中的预算或删除现有模型；新约定用于后续启动安排。

## 2026-10-16 当前：训练 GPU1、评估 GPU0（最终用户指定）

- 用户先要求换卡，随后最终明确指定 **训练 GPU1、独立评估 GPU0**。旧训练 PID 3207275 已经正常 SIGTERM 停止，旧独立评估子进程随之退出，未完成评估状态标为 cancelled；旧 TensorBoard 已停止并释放 39007。只操作本工作区该训练及其子进程，其他进程未动，旧模型/日志保留。
- 最新落盘为旧运行 `model_9000.pt`，原生 common_step_counter=216072，相对本次 4000 轮阶段起点 216024 已保存 **2 次更新**；未落盘的一小段需重算。新进程从此点完整恢复，继续 **3998 次更新**，总预算仍为 4000。实际保存学习率 **0.00017085937500000009**，17 个 Adam 状态和原课程计数完整加载；冻结环境差异为 **空列表**，奖励/采样/课程/观测/噪声/推扰均不改。
- 当前训练 PID **3213232**，run_id `run-fe94561c5fc641e6b996479e4764e28a`，运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-16_02-30-34_czq_xgoduck_walking_teacher_resume9000_heading025_4096env_3998iter_gpu1_evalgpu0`；启动记录 `run_logs/2026-10-16_02-30-21-168204_czq_xgoduck_walking_teacher_resume9000_heading025_4096env_3998iter_gpu1_evalgpu0_web.json`。已确认 running 和实际多轮更新，不得未经新指令停止或重复启动。
- 新 `start_training.py --evaluation-gpu 0` 通过子进程环境单独设置评估卡，默认保留旧的跟随训练卡行为；本轮训练环境 CUDA_VISIBLE_DEVICES=1，评估 PID **3213736** 的 CUDA_VISIBLE_DEVICES=0，均已检查实际进程环境。冻结 runtime 和启动 JSON 保存两张卡及已完成轮数偏移。当前 TensorBoard 端口 **46705**，自动绑定新训练进程。
- 迁移时通过 `MICRODUCK_EVALUATION_COMPLETED_OFFSET=2` 保留前段已保存的 2 次更新统计，按累计 2000/4000 次更新评估。新进程原生编号 9000–12997（原生 resume 保留源编号），评估起点 9000、累计 2000 次时 10997、最终 12997。只增加运行调度信息，不改 PPO 或物理任务配置；没有额外重新做 GPU 冒烟训练。

## 2026-10-16 当前：从 8999 完整续训 4000 轮

- 用户已明确授权从本轮 model_8999 续训 4000 轮、每新增 2000 轮评估，并要求略微提高新增项权重。已将新增初始航向惩罚从 -0.2 调为 **-0.25**（强度 +25%，尺度仍 30°），纯平移正奖励 1.5、其他窗口正奖励 0.5 保持。没有改变其他训练环境参数。
- 正式 PID **3207275**，run_id `run-44d49cfa81ee446896b80b742c182590`，GPU1、4096 环境、seed42。运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-16_02-20-22_czq_xgoduck_walking_teacher_resume8999_heading025_4096env_4000iter_gpu1`；启动记录 `run_logs/2026-10-16_02-20-11-787918_czq_xgoduck_walking_teacher_resume8999_heading025_4096env_4000iter_gpu1_web.json`。已确认 running 和多个实际训练轮次；不得未经新指令停止或重复启动。
- 父运行 model_8999 SHA256 `9e322dcdb00cddaffaf502e64928e3f995fbd285cd997d44372bd64ca80e6108`。复用 `build_resume_config` 从父冻结配置及其字典顺序恢复，仍使用原生 runner.load 恢复 actor/critic/Adam/归一化/std。实际初始学习率 **0.00011390625000000006**、原课程计数 **216024**，首回合长度随机化 True；新物理回合和窗口，不恢复整个仿真现场。冻结环境差异仅新增 `initial_heading_drift` 与窗口参数 `initial_heading_std_deg=30`。
- 原生轮号 8999–12998，共 4000 次更新。评估按本次已完成更新次数触发：起点 8999、完成 2000 次后的 10998、最终 12998。8999 不对齐 250 保存间隔，所以现有 logger 回调在需要时调用原生 save 保存评估 checkpoint，普通保存和最终保存继续走官方逻辑，避免漏评估/重复写同一文件。不重写 PPO 或训练循环。
- 唯一 64 环境、5 轮任务冒烟通过，产物 `/tmp/microduck-feetch-smoke-huh2k9ik`，stdout `/tmp/microduck-heading025-resume8999-smoke-Dhoy445O.log`。正式 Web v1 已冻结父配置差异/权重/源模型 hash，TensorBoard 自动绑定端口 **39007**。滤波评估与主训练指标继续分开，历史模型、报告、日志保留。

## 2026-10-16 最新：弱初始航向惩罚与分组滤波统计

- 用户随后明确授权先评估一次；已完成同一已结束运行中 model_3000 与 model_8999 的滤波重评估。GPU1 顺序执行现有 `walking_evaluation`，64 环境、4 固定种子、每类 256 次、8 类各自统计，每模型 2048 次；新输出目录为该运行的 `evaluations/filtered_20261016_bhBAA8lV`。使用源运行完整冻结配置和确定性策略，正常噪声/DR 保留，不追加外推；不加载新增航向惩罚到历史配置，不进行任何学习器更新，不覆盖原报告。两评估进程均已正常退出。本次只获评估授权，没有新的训练授权。
- 纯前进结果：沿向净速度 0.1322→0.1978 m/s，横向净速度绝对值 0.0358→0.0768 m/s，窗口平均初始航向偏差 13.45°→18.57°，净运动 MAPE 59.34%→48.09%。四个种子均显示更快但横向偏移/偏航增大；不能将净速度改善当作走直改善。两模型有效配置与评估代码 hash 一致；基线 actor/归一化/std 的 13 个状态张量与原 model_3000 完全一致。完整对比已保存该子目录的 `对比结果.md`。新增弱初始航向惩罚尚未进行训练，当前数据不是其效果验证。
- 评估入口新增可选 `--output-directory`（限定在该运行子目录，指定目录的已有报告拒绝覆盖），逐类打印进度，并记录 checkpoint/config/评估代码 hash。原自动评估默认路径不变；不改共享 Web 或环境。
- 用户要求过滤步态摆动、平移/转向分组统计，随后明确要求在现有基础上增加较弱的初始航向惩罚。新 `initial_heading_drift` 权重 -0.2，尺度 30°，用完整 1 秒窗口内相对连续纯平移起始航向的圆周平均误差计算 `1-exp(-(error/30°)^2)`，每秒最多扣 0.2 分。起始航向跨窗口和纯平移重采样/速度改变保留，转向、停站、无效状态或 reset 后释放。不新增瞬时 yaw 惩罚；原纯平移正奖励仍 1.5、其他指令仍 0.5，原正奖励的每窗实际位置/航向重锚语义保留，其余任务参数不改。
- 复用现有窗口保存有方向的净运动，评估新增 `full_filtered_*` / `steady_filtered_*`；先平均有方向运动，再算误差，纯平移参考连续段初始航向，转向比较净转角和弧线净位移。保持原类别分组和所有旧指标；记录沿向/横向净速度、初始航向偏差与有效窗口数。只写后续评估 JSON/TensorBoard，不改共享 Web。历史快照没有新惩罚项时不自动加惩罚。
- 已通过 CPU 实际奖励函数/统计边界核对，未启动仿真或 GPU 任务。首次核对的重置断言误把停站样本也要求持有航向，修正验证断言后通过；实现的 reset 逻辑未因此改动。模型行为效果尚未验证；actor 未增加起始航向误差观测，不能保证已偏后像闭环一样回正。
- 上一轮 PID 2750892 对应 run-6c831920d42548e7a1387ccfe6f6c101 的 6000 轮和最终 model_8999 评估均已自然完成。旧模型、日志和评估不改。旧报告未存逐步轨迹，不能补算这些新滤波指标；用户随后仅授权本节首条记录的重评估，不启动新训练。细节见 docs/XGODUCK_WINDOW_DISPLACEMENT_PLAN.md。

## 2026-10-15 最新：仅增强纯平移窗口奖励

- 用户当前要求解决平移走偏，仅提高纯平移环境的现有窗口奖励。默认 `pure_translation_scale=3`，基础权重 0.5 保持；纯平移等效权重 1.5，其余指令仍为 0.5。纯平移以平移 command 模长至少 0.05 且 yaw command 绝对值不超过 1e-6 筛选，不按实际身体 yaw 摆动筛选。
- 不改变原评分公式、1 秒窗口、每窗实际位置/航向锚点、容差、原奖励、采样、课程、PPO、观测、噪声/DR 和推扰。每窗重锚点仍不能追回长期累计偏差；提高权重的效果尚未验证。原始得分与误差统计保持未加权，增加基础/纯平移权重日志，manifest 从实际配置读取参数。
- 历史冻结快照缺少新参数时缩放默认 1。上一轮 PID 2269717 对应 run-090225f7df2d41348dee310f177300f7 的 4000 轮和最终 model_6999 评估已自然完成，日志与模型保留。
- 用户随后已明确授权启动 6000 轮。本轮 PID 2750892，run_id `run-6c831920d42548e7a1387ccfe6f6c101`，目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-15_09-42-07_czq_xgoduck_walking_teacher_from3000_window1s_puretranslation15_4096env_6000iter_gpu1`。GPU1、4096 环境、seed42，从原行走 model_3000.pt 完整恢复 actor/critic/Adam/归一化/动作 std，初始实际学习率 0.0001316872427983539，原课程计数 72024；新增 6000 轮，原生轮号 3000–8999。每新增 2000 轮独立评估，另有基线和最终模型评估，训练/评估数据继续分开。
- 唯一 GPU 任务冒烟已通过：64 环境、5 轮，产物 `/tmp/microduck-feetch-smoke-3ybjh8qk`，stdout `/tmp/microduck-puretranslation15-smoke-F1ET47wD.log`。日志确认纯平移最高 1.5 分/秒、其余 0.5 分/秒。正式 Web v1 冻结配置已核对，TensorBoard 自动绑定端口 42659；未经新指令不要停止或重复启动。启动记录 `run_logs/2026-10-15_09-41-55-694859_czq_xgoduck_walking_teacher_from3000_window1s_puretranslation15_4096env_6000iter_gpu1_web.json`。

## 2026-10-14 最新：独立位移窗口奖励（覆盖下面旧实验记录）

- 用户已确认在普通任务上只增加一项窗口奖励，并明确每个窗口从实际位置和实际航向重新起算。窗口 1 秒，位移/净转角相对误差容差 0.5，无转向时平均航向容差 20°，每秒最高新增 0.5 分；静止/反向不给该项奖金。不沿用第一窗目标，不追赶前窗误差；重采样/命令变化/reset 作废未完成窗。
- 只在 `Mjlab-Velocity-Flat-XgoDuck-Teacher` 的原冻结普通环境上添加 `window_displacement_tracking` 原生状态奖励项。原奖励、采样、课程、推扰、噪声/DR、观测、PPO 均沿用普通任务。训练和现有独立评估补充完整窗口误差统计，未改共享 Web、策略输入或其他任务。
- 用户授权 GPU1、4096 环境，从原行走 model_3000.pt 完整恢复 actor/critic/Adam/归一化/动作 std，实际初始学习率 0.0001316872427983539，原课程计数 72024 控制步，追加 4000 轮（原生 3000–6999）。每新增 2000 轮独立评估，另保留初始基线和最终模型评估，Web v1 日志及绑定 TensorBoard 沿用已有入口。
- 唯一任务冒烟已通过：64 环境、5 轮，产物 `/tmp/microduck-feetch-smoke-0k4_9n_p`，stdout `/tmp/microduck-window1s-smoke-20261014.log`。没有额外 CPU 测试套件。正式进程 PID 2269717，run_id `run-090225f7df2d41348dee310f177300f7`，目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-14_11-01-59_czq_xgoduck_walking_teacher_from3000_window1s_4096env_4000iter_gpu1`。TensorBoard 自动绑定端口 34483，基线评估已后台启动。实际冻结环境与源配置的唯一差异为新增该奖励项；完整学习器、17 个 Adam 状态及原课程计数已确认加载。未经新指令不要停止或重复启动。
- 细节见 `docs/XGODUCK_WINDOW_DISPLACEMENT_PLAN.md`。仅证明任务能运行和窗口奖励会结算，尚不能宣称行走误差已改善。

## 2026-10-14 最新：普通任务回退完成（覆盖下面旧实验记录）

- 用户要求恢复普通任务，并明确选择“先完成回退，纠偏方案确认后实现”。`Mjlab-Velocity-Flat-XgoDuck-Teacher` 的默认训练环境已经恢复原始 XgoDuck 普通速度运行的完整冻结环境配置；只保留日志/独立评估壳。奖励权重 2/2、std 0.316227766/0.707106781，取消新增相对奖励/惩罚、零目标漂移项、精度/速度课程和八类互斥训练采样。恢复原采样、原课程/站立比例、原 ±0.20 m/s / 3–6 秒推扰。配置与原快照完整相等，未运行物理步进。
- 完整学习器仍经官方加载，使用 checkpoint 的实际学习率，普通任务课程计数由原生 loader 恢复，不再归零。原 model_3000 计数为 72024 控制步。历史实验的自定义函数保留供冻结快照读取，两个旧教师环境快照均核对可恢复；不改它们已保存的配置和模型。
- 上一轮 PID 3064073 已自然完成 4000 轮和最终 model_6999 评估，不再运行。本次没有停止进程，也没有启动新的训练/仿真/渲染；不能把回退视为新 GPU 任务授权。
- 下一步只是方案评审：docs/XGODUCK_WINDOW_DISPLACEMENT_PLAN.md 写明同 command 的区间净位移、机身/世界坐标、转弯参考积分、方向与进度分开、独立窗/累计轨迹区别和 actor 可观测性问题。窗口 1 秒等数值只是候选，尚未实现。不得擅自加位移奖励、换 yaw 输入含义、改变 61 维观测或修改共享 Web。

## 2026-10-14 当前状态（覆盖下面运行中的旧记录）

- 用户已授权修正并启动 4000 轮。当前 PID 3064073，run_id `run-0a5add6d1f6c4baabffea8bbedaf5e65`，任务 `Mjlab-Velocity-Flat-XgoDuck-Teacher`，GPU1、4096 环境，原 model_3000.pt 原生完整加载 actor/critic/Adam/归一化/动作 std；构造时与 Adam 参数组学习率均为原 checkpoint 的 0.0001316872427983539。原生轮号 3000–6999，新任务课程从新增轮数 0 开始。源模型和其他任务不改；未经新指令不得停止或重复启动。
- 当前运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-14_01-25-13_czq_xgoduck_walking_teacher_from3000_fullppo_relative_4096env_4000iter_gpu1`，启动日志前缀 `run_logs/2026-10-14_01-24-59-768181_czq_xgoduck_walking_teacher_from3000_fullppo_relative_4096env_4000iter_gpu1_web`。TensorBoard 已自动绑定，端口 38939，Web v1 冻结配置/父模型 hash 已保存。初始化基线为本轮 model_3000；每新增约 2000 轮及最终模型后台评估，原生轮号 5000/6999，评估数据独立于训练面板。低中高速分组结果额外写入已有评估 JSON 和 TensorBoard，不改共享 Web。
- 原竖直/roll-pitch 容差已恢复并在课程中固定为 sqrt(0.1)/sqrt(0.5)。速度精度正奖励换成相对误差指数奖励，减去 rho=1 的静止基线；保留原容差的身体稳定因子。零目标轴没有正跟踪奖金，漂移用绝对尺度 0.05 m/s、0.10 rad/s 的 Huber 惩罚。既有权重/速度课程、八类概率、噪声/DR、单一弱推扰保留；本次新增 4000 轮不触发原新增 6000 轮前进上限 0.50 的节点。
- 只运行 64 环境、5 轮任务冒烟。首轮在加载后错误继承混合任务 reset 逻辑，统计访问尚未建立的 reset_buf 失败，输出 `/tmp/microduck-feetch-smoke-s9ieiykc`。行走 runner 已改为直接使用原生速度 loader、取消混合任务 reset，修正后的同一冒烟通过：`/tmp/microduck-feetch-smoke-ag2t7c6y`、stdout `/tmp/microduck-walking-revision-smoke.log`。未新增 CPU 测试套件或修改公共环境。
- 上一轮行走教师 run-3091af8ac88b48fc836d5d1361028cbd 已正常完成 10000 轮和最终评估，源模型/日志保留。最终纯前进/后退/侧移稳态 MAPE 约 100%，实际速度接近零，不将其 model_9999 当作改善后的教师。
- 已只读核对 model_0 actor 全部张量与源 model_3000 完全一致。第 100 轮训练已明显少动。原 checkpoint Adam lr=0.000131687，新 actor-only 热启动 lr=0.001、critic/Adam 状态重新初始化；这是待隔离风险，不能宣称唯一根因已证明。
- 用户要求避免低速不动刷高分，已按随后明确指令实施；具体公式与运行记录见 docs/XGODUCK_WALKING_TEACHER_PLAN.md 的 2026-10-14 小节。训练能正常启动不代表行为已验证改善，不把某一配置差异宣称为已证明的唯一根因；恢复教师、混合任务和共享环境保持各自原配置。
- 最新重点：用户要求着重解决低速静止收益高于运动，必须比较完整回报而非只看负的静止跟踪项。已有原生 4211 轮日志纯前进目标/实际速度模长均值约 0.225/0.053 m/s、MAPE 92.1%，问题尚未证明解决。数学回报分差及配对审计要求记录在上述方案末尾；未启动额外仿真或修改运行中的代码。参考仓库 heading_control_stiffness=0.5 是角度误差到角速度的 P 系数，普通任务 rel_heading_envs=0；实机滑轮实际传入 ±0.5 rad 的航向误差，接口不同，不能直接套给当前 yaw-rate 策略。

## 2026-10-13 当前训练与混合运行状态（覆盖下面旧记录）

- 最新行走教师已获确认并运行：PID 2904261、run_id `run-3091af8ac88b48fc836d5d1361028cbd`，任务 `Mjlab-Velocity-Flat-XgoDuck-Teacher`，GPU1、4096 环境、新训练 10000 轮，从原行走 model_3000.pt 热启动 actor/归一化/逐关节动作 std，critic/优化器/新课程计数重新初始化，纯原生 PPO，无 BC。新训练第 6000 轮前进上限改为 0.50 m/s；侧移最终按原任务 ±0.30 m/s，后退最终 0.40、yaw 1.0。每 2000 轮后台独立评估，另有初始化基线与最终模型评估。日志前缀 `run_logs/2026-10-13_13-29-08-023206_czq_xgoduck_walking_teacher_from3000_4096env_10000iter_gpu1_web`；运行目录 `logs/rsl_rl/xgoduck_walking_teacher/2026-10-13_13-29-25_czq_xgoduck_walking_teacher_from3000_4096env_10000iter_gpu1`。完整方案及实际变更见 docs/XGODUCK_WALKING_TEACHER_PLAN.md。当前已确认多个训练轮次，不得重复启动或未经新指令停止。
- 用户明确说“本次允许”修改共享 Web：仅命令类型识别、行走分类指标标签和独立行走评估面板。已修改 rl-training-ui/workers/command_types.py 和前端组件；不改另一个 agent 负责的策略加载入口，不重启共享服务或影响其他进程。冒烟修正后 64 环境 5 轮通过；未另跑 CPU 测试套件。两次零训练轮数的启动失败诊断已移到 /tmp，源模型保留。初始化基线保存已放在官方 Writer 初始化后，model_0 保留加载的原始 actor，native save 0 的首次覆盖被跳过；其余 checkpoint 沿用官方保存。
- 最新状态：用户明确要求先停止混合训练，先处理行走教师跟踪不准的问题。PID 1051888 已正常停止，run_id `run-43a3199974a045448dc14ebab4eb9a17` 标记 stopped，最后日志轮数 5646，最新保存模型 model_5500.pt。第 5500 轮评估恢复 1280/1280，站立起点行走 xy/yaw 相对误差 79.74%/57.90%，没有持续改善。TensorBoard 已停止，端口 34803 释放。保留全部模型和日志；未经新的明确授权不得重新启动训练。用户提出偶尔推倒只是想法，没有要求实现；不新增强制推倒事件。
- 用户授权：当前评估完成后，若跟踪误差未改善，则增加站稳后的相对误差约束并续训。第 4000 轮评估已完成：恢复 1277/1280（99.77%），站立起点行走 xy/yaw 相对误差 79.24%/57.67%，未改善。
- 已正常停止本工作区旧混合训练 PID 4168055，父 run_id `run-d01453dcfc874d45a17ade85d2539109` 标记 stopped；源模型和全部日志保留。
- 新运行 PID 1051888，run_id `run-43a3199974a045448dc14ebab4eb9a17`，启动 metadata `run_logs/2026-10-13_08-29-40-534824_czq_xgoduck_tracking_refine_resume4000_4096env_6000iter_gpu1_web.json`。GPU1、4096 环境、seed42，完整恢复父 model_4000.pt 的 actor/critic/PPO 和 BC 优化器、原生轮数与课程；追加 6000 轮，原生计数 4000–9999。已确认 running 和多个实际训练轮次。
- 只增加 `relative_linear_velocity`（-0.3）和 `relative_angular_velocity`（-0.5），原生 RewardTermCfg 使用本地 `standing_relative_velocity_penalty`。损失 rho/(1+rho)，目标幅度 >0.05；恢复状态、低高度或倾角不合格时不启用，完成原有恢复判定后 0.5 秒渐入。其余奖励、教师/BC、课程、观测、噪声/DR、推扰、指令范围和评估标准不变。源配置逐字段差异写入 Web 冻结配置。
- 新惩罚通过显式 `--flat-tracking-refinement` 加在父冻结配置上，不改任务默认值。细节见 docs/XGODUCK_TRACKING_REFINEMENT.md。纯后退/侧移专门采样尚未增加；速度上限未提高；倾角式教师选择和旧动作平滑门控也未改。
- 仅做一次 64 环境 5 轮 GPU 冒烟，输出 `/tmp/microduck-feetch-smoke-sh3izyjd`，已通过；未另做 CPU 检查。新 TensorBoard 自动绑定训练 PID，端口 34803，Web 标准日志有效。
- 用户指定另一个 agent 处理 Web 策略加载对 PPO 扩展类的兼容性，本 agent 不修改该加载入口。

## 优先复用 mjlab 官方体系

- 用户明确要求：先查当前 mjlab/RSL-RL 的官方实现和示例，确认已有能力后直接使用；不能因为不熟悉接口就自行另造实现。
- 任务注册、训练循环、PPO、续训、checkpoint 保存/加载，以及课程、事件、奖励、观测管理，优先使用现有官方接口。本地只保留机器人/任务具体配置和官方未覆盖的最小补充，例如本任务课程状态与 Web 日志接入。
- 调整既有实验时以原运行配置为基准，只改用户指定的字段，完整保留其余配置与语义顺序。不要层层叠加当前默认值或隐式改变启动行为。
- 需要自定义时先说明官方能力缺在哪里及本地补充范围；不要重写已具备的功能，不得以“封装”名义悄悄改奖励、成功判据、噪声或随机化。
- 整理入口与准备后续配置不等于获得重启当前训练的许可；保持当前进程，除非用户明确授权停止或切换。

- 必须遵守 `/home/renatus/AGENTS.md`；运行共享环境前读取 `/home/renatus/mjlab/使用说明.md`。
- 此目录为独立工作区；来源 clean-czq、权威源 microduck_sim 和共享 .venv 只读。
- 统一经 `/home/renatus/mjlab/mjlab.sh` 运行；禁止 uv sync、uv add、pip 安装/卸载和修改共享环境。
- GPU 训练、物理步进、渲染需用户明确授权，以最新会话指令为准。2026-10-10 已完成 64 环境、5 轮试跑；随后用户明确授权停止其下午旧训练，并在本工作区启动 4096 环境、10000 轮、GPU 1 的正式训练。后续操作按最新会话授权执行。
- 工作区注册 `Mjlab-Velocity-Flat-XgoDuck`、`Mjlab-Velocity-Flat-Feetch`、`Mjlab-VelStand-Flat-XgoDuck`、`Mjlab-StandUp-Flat-XgoDuck-Teacher` 和用户于 2026-10-13 同意的 `Mjlab-Velocity-Flat-XgoDuck-Teacher`；清理其余 mjlab 内置任务只在本工作区进程实现，禁止修改共享框架文件。
- 模型及执行器参数来自 LuwuDynamics/xgoduck_rl 提交 `326d77a1122870bdefa2c36403937502c958e69c`。
- 活跃模型：`robot/xgoduck/robot_walk.xml`；BAM 使用 `robot/xgoduck/params/1910_m6.json` 和 `robot/xgoduck_constants.py`。
- 继承 clean-czq 速度任务模板；陆吾平地适配在 `tasks/xgoduck_velocity_env_cfg.py`。
- 保留 actor 61 维、action 14 维、标准关节顺序与观测归一化；导出经 scripts/export.py。
- 保留 expand_bam_friction_fields 启动事件与 FrictionDRBamActuator 初始化补丁。
- 域随机化不得随 reset 累积；新增自定义 MDP 函数放 tasks/mdp.py。
- 首次 GPU 验证只用 64 环境、5 轮；scripts/smoke_velocity.py 将日志和权重放 /tmp。
- 陆吾公开模型 P=5、总质量约 0.8 kg；新增飞特任务暂用厂家默认 P=32。两者都不能表述为用户舵机 P32/D40 的实测辨识结果。

- 正式训练使用 `scripts/train_velocity.py`，保持 web v1 manifest、UTC 目录、完整有效配置快照、配置 hash 和生命周期状态；不要重复启动已运行的 10000 轮任务。
- 自主后台启动入口为 `scripts/start_training.py`，调用正式训练入口并创建 run_logs 启动 JSON/终端日志；默认 GPU1、4096 环境、10000 轮、seed=42，从头训练。相同任务在本工作区已有进程时拒绝重复启动。操作说明见 docs/独立启动训练.md。
- 正式入口在创建本轮 manifest 后调用 rl-training-ui/integration/tensorboard_service.py，后台管理本轮 CPU TensorBoard。服务身份保存于运行目录 tensorboard.json；Web 按 run_id 同源代理打开。训练 PID/启动时刻绑定，退出后只停止该服务并释放端口；不得全局 pkill。管理与手动命令见 docs/TensorBoard操作指南.md。

- Feetch 任务使用 ftservo/ftservo-bam 提交 `4f7c0b0de3debf9c1ab254fc9654676e8aab9317` 的 HD1910 M6 原始参数；控制适配在 `actuator/hd1910_bam.py`，配置在 `robot/feetch_constants.py`，P=32 是厂家默认假设，仅 P 控制，未辨识用户 D/I。日志 experiment 为 `feetch_velocity`。
- 新 Feetch 任务目前只做 CPU 接入检查，未启动 GPU 验证或训练。陆吾原行走训练已于 2026-10-11 完成，原日志和权重保留；后续首次 Feetch GPU 检查仍需授权，并使用 64 环境、5 轮及 /tmp 输出。

- 2026-10-11 混合运行 `run-69b05b4d2d6e4939a11a8f8c7b4401a3` 从行走 3000 热启动，出现持续倒地；按用户要求已停止，Web 状态为 stopped，日志/已有权重保留。不得把这轮退化权重作为恢复教师初始化。
- 混合任务建议从 model_3000.pt 迁移 actor + 归一化；通过 scripts/train_velocity.py --warmstart-checkpoint 接入，critic/优化器/轮数/课程重新初始化，web manifest 保存父运行和权重 hash。普通全量 resume 不用于跨任务迁移。细节见 XGODUCK_VELSTAND.md。
- 用户已要求在 GPU1 先做恢复教师课程；新增独立教师，采用分教师训练/逆向起点课程，BAM 仍为陆吾 P5。教师从头训练，4096 环境、10000 轮预算；已通过 64 环境、5 轮 /tmp 检查。以运行 manifest 为实际训练状态依据。
- 2026-10-11 用户要求统一中性命名并重新开始：运行名使用 czq_xgoduck_recovery_teacher_4096env_10000iter_gpu1。旧教师与失败混合训练记录完整归档到 /home/renatus/microduck-sim-feetch-czq-archive/2026-10-11_rename_recovery_teacher；原来源记录也保存在该归档，不要改写历史记录或删除署名/许可。
- 2026-10-12 用户要求修订教师课程：阶段 0/1 各 2000 PPO 轮自动晋级，阶段 2/3 分别用宽松/正常分类成功率且连续两个充分采样窗口，阶段 4 加强 DR、严格成功率且连续三个窗口；每个窗口每个启用类别至少 256 个完成回合。头/躯干目标从开始就有非零分布，水平小推扰从阶段 0 开始并逐步加强。成功判据和姿态目录未改；未实现双教师 BC。详见 docs/XGODUCK_RECOVERY_TEACHER.md。旧运行记录不得改写。
- 教师续训恢复学习器、绝对轮数与对应 checkpoint 的阶段计时；新回合和未完成窗口重新累计，不恢复整个物理/RNG 现场。原始源运行 `2026-10-12_01-54-39_czq_xgoduck_recovery_teacher_v2_4096env_10000iter_gpu1` 已停止，model_8000.pt 保留，是当前续训唯一初始化来源。详见 docs/独立启动训练.md。
- 首回合长度随机化曾被续训入口错误关闭，已恢复原训练的 True。2026-10-12 用户明确要求清理两次错误启动，相关目录、启动 JSON/终端日志、TensorBoard 日志以及三份错误 checkpoint 和一个 ONNX 已删除，不再保留或归档这些错误产物。源训练与当前修正版未删除；不得只用“统计清零”解释有充分样本的低成功率。
- 最新修正版正式运行：北京时间 2026-10-12 19:21:11 提交，PID 1782509，run_id `run-966ab80acd5343398b2d72c46ddd4502`，启动记录 `run_logs/2026-10-12_11-21-11-031812_czq_xgoduck_recovery_teacher_stage2_resume8000_quiet2s_randomstart_4096env_12000iter_gpu1_web.json`。原 model_8000/阶段 2，GPU1、4096 环境追加 12000 轮，8001→20000，末尾 2 秒停外推，其他噪声、DR、奖励和后续课程规则继承。`initial_episode_length_randomization=true` 已写入有效配置并在运行中生效，日志回合结束计数显示错开重置而非全部同步。已确认 learning/running 和 Web TensorBoard HTTP 200。当前 TensorBoard PID 1784904、端口 34601。不要擅自停止或重复启动，后续成功率只按已完成分类窗口报告；修正启动差异不等于已证实解决成功率下降。
- 用户要求以原启动配置为基准，避免默认配置层层覆盖，且使用 mjlab 官方续训。未来入口现使用父运行完整冻结配置恢复，仅允许预算/运行身份、官方 checkpoint 选择字段与末尾停推差异。值来自哈希校验的 JSON，旧 YAML 仅保留观测/事件顺序，新快照保存 config_mapping_orders 和 resume_config_changes。正式教师加载走官方 resume/load_run/load_checkpoint/get_checkpoint_path/runner.load，只补本地课程状态和 Web；不得重新实现 PPO 加载。32 项 CPU 检查通过，当前 PID 1782509 不会自动采用这些入口整理，也没有额外重启或 GPU 测试。在当前完整配置、顺序、资产和状态核对范围内没有发现其他误改。详情见 docs/续训继承核对_20261012.md。
