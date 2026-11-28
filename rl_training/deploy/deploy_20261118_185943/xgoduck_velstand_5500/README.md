# Mjlab-VelStand-Flat-XgoDuck 部署策略

来源：`model_5500.pt`，训练目录 `2026-10-13_08-29-55_czq_xgoduck_tracking_refine_resume4000_4096env_6000iter_gpu1`。

- `policy.onnx`：原生导出，输入 `obs` 为 float32 `[1,61]`，输出 `actions` 为 float32 `[1,14]`。
- 控制频率 **50 Hz**。观测归一化已嵌入模型，推理端不要再归一化；输出使用确定性动作均值。
- 命令 `[vx,vy,yaw_rate]` 是机身坐标系速度，单位 m/s、m/s、rad/s；`[0,0,0]` 为零速度目标。行走与倒地恢复共用这个学生策略，无需教师网络或额外起身标志。
- 头部命令默认4维零，身体命令默认6维零。61维输入的排列和含义见 `deployment_contract.json`。
- 关节目标为 **HOME + raw_action**，单位 rad；完整精度 HOME 和14关节顺序见契约。不要把 ONNX 输出直接当绝对角度。
- 上一动作观测填写上一步原始网络输出，加载/重置时为14维零。IMU需先对齐训练的躯干坐标系，重力为单位向量，站直约 `[0,0,-1]`。
- 仿真 MuJoCo 元数据中的 `joint_stiffness` 不能直接当舵机固件 P 值；本策略训练使用的 `kp_fw` 为5。实机零点、方向和限位由你的现有驱动标定处理。
- `deployment_contract.json` 提供推理接口和来源记录；在实机程序中配置该 ONNX 的加载路径和上述命令接口。

已通过 ONNX 检查及64组输入的 PyTorch/ONNX CPU 比对，最大绝对误差 `9.53674316e-07`。本次未进行物理回放或实机测试。
