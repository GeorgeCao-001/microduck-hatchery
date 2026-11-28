# TensorBoard 自动关联与手动操作

## 自动模式

以后经 `scripts/start_training.py` 或 Web 的“开始训练”按钮启动，会自动后台启动本轮 TensorBoard。每个 TensorBoard 只读本轮运行目录，自动申请空闲端口，不占 GPU。

在 RL Studio 选择对应训练记录，点击“TensorBoard”或左侧“打开 TensorBoard”，会打开本轮服务。页面经 Web 同源转发：当前只需要转发 Web 的端口（当前服务为 5181），无需再填写地址或转发自动申请的 TensorBoard 端口。

运行目录中保存：

- `tensorboard.json`：训练 PID/启动身份、管理进程 PID、TensorBoard PID、实际端口、地址、状态。
- `tensorboard.stdout.log`：TensorBoard 输出。
- `tensorboard.supervisor.log`：管理进程输出。

训练结束、正常停止或训练进程异常消失后，管理进程停止自己创建的 TensorBoard 并释放端口。单独停止 TensorBoard 不影响训练。关闭网页或 Web 服务不会停止训练或这个管理进程。

当前这轮训练启动时尚未接入此功能，已经补挂服务，无需重启训练。只有已运行的自动服务才能直接跳转；已结束训练的曲线可按下面的手动命令重新打开。

## 查看或单独停止自动服务

将 `META` 设置为 `start_training.py` 打印的 Metadata 路径。本轮为：

```bash
META='/home/renatus/microduck-sim-feetch-czq/run_logs/2026-10-11_09-46-39-741237_czq_xgoduck_recovery_teacher_4096env_10000iter_gpu1_web.json'

/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -B scripts/manage_tensorboard.py status --launch-metadata "$META"
```

停止本轮 TensorBoard，保留训练进程：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -B scripts/manage_tensorboard.py stop --launch-metadata "$META"
```

训练仍在运行时，可重新挂上；重复 attach 会复用已有服务：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -B scripts/manage_tensorboard.py attach --launch-metadata "$META"
```

## 自己手动前台启动

先选择要查看的运行目录。本轮目录为：

```bash
RUN_DIR='/home/renatus/microduck-sim-feetch-czq/logs/rsl_rl/xgoduck_recovery_teacher/2026-10-11_09-46-55_czq_xgoduck_recovery_teacher_4096env_10000iter_gpu1'
```

前台启动：

```bash
/home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -B -m tensorboard.main \
  --logdir "$RUN_DIR" --host 127.0.0.1 --port 6006 \
  --load_fast false --reload_interval 10
```

这个终端会被占用；按 **Ctrl+C** 结束 TensorBoard，训练不受影响。VS Code Ports 转发 6006 后，浏览器打开 `http://127.0.0.1:6006`。如果要在 Web 中使用手动服务，填写该浏览器可访问的地址。

## 自己手动后台启动与结束

先按上面设置 `RUN_DIR`，然后执行：

```bash
TB_OUT='/home/renatus/microduck-sim-feetch-czq/run_logs/manual_tensorboard_6006.log'
TB_PID_FILE='/home/renatus/microduck-sim-feetch-czq/run_logs/manual_tensorboard_6006.pid'

nohup /home/renatus/mjlab/mjlab.sh /home/renatus/microduck-sim-feetch-czq \
  python -u -B -m tensorboard.main \
  --logdir "$RUN_DIR" --host 127.0.0.1 --port 6006 \
  --load_fast false --reload_interval 10 \
  > "$TB_OUT" 2>&1 < /dev/null &
TB_PID=$!
printf '%s\n' "$TB_PID" > "$TB_PID_FILE"
printf 'TensorBoard PID: %s\n' "$TB_PID"
```

检查是否成功启动：

```bash
tail -n 20 "$TB_OUT"
ps -p "$(cat "$TB_PID_FILE")" -o pid,args
```

稍等几秒，日志应显示 TensorBoard 地址。断开 SSH 后也会继续运行；这种手动后台方式不会随训练结束自动退出。

结束手动后台进程：

```bash
TB_PID=$(cat /home/renatus/microduck-sim-feetch-czq/run_logs/manual_tensorboard_6006.pid)
ps -p "$TB_PID" -o pid,args
# 确认上面显示的是你刚启动的 TensorBoard，再执行：
kill -TERM "$TB_PID"
```

6006 已占用时选另一个端口，例如 6008，并相应修改日志文件名、PID 文件名与端口转发。不要覆盖仍在使用的 PID 文件，不要按进程名称批量停止其他人的 TensorBoard。
