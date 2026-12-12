"""串联场景、视觉、控制、日志和画面输出，运行完整跟随实验。"""
import csv
import math
import time
from contextlib import ExitStack, redirect_stdout
from io import StringIO

import cv2
import mujoco as mj
import numpy as np

from .config import CONTROL_DT, IMAGE_HEIGHT, IMAGE_WIDTH, VISION_STEPS
from .follower import Follower
from .scene import make_scene
from .target import MovingBoard


def head_frames(seconds, renderer, model, data, policy, motion, vision_steps=VISION_STEPS):
    """每个视觉周期交出一张头部图像，恢复后按当前速度指令行走。"""
    for tick in range(math.ceil(seconds / CONTROL_DT)):
        motion.update(data.time, data)
        mj.mj_forward(model, data)
        if tick % vision_steps == 0:
            renderer.update_scene(data, camera="head_camera")
            yield renderer.render()
        policy.apply_action(policy.infer())
        mj.mj_step(model, data, nstep=4)


def set_velocity(policy, v, w):
    with redirect_stdout(StringIO()):
        policy.set_vel_cmd(v, 0., w)


class FrameOutput:
    """用同一时间基准保存日志、视频，显示俯视和头部画面。"""

    def __init__(self, args, stack, model, title, csv_fields, vision_steps=VISION_STEPS):
        self.renderer = stack.enter_context(mj.Renderer(model, IMAGE_HEIGHT, IMAGE_WIDTH))
        self.show = args.show
        self.title = title
        self.writer = None
        self.log = None
        self.observer = mj.MjvCamera()
        self.observer.distance, self.observer.azimuth, self.observer.elevation = 2, 0, -90
        if args.video:
            self.writer = cv2.VideoWriter(str(args.video), cv2.VideoWriter_fourcc(*"mp4v"),
                                          1/(vision_steps*CONTROL_DT),
                                          (2*IMAGE_WIDTH, IMAGE_HEIGHT))
            if not self.writer.isOpened():
                raise RuntimeError("Cannot save video")
            stack.callback(self.writer.release)
        if self.show:
            cv2.namedWindow(title)
            stack.callback(cv2.destroyAllWindows)
        if args.csv:
            self.log = csv.writer(stack.enter_context(args.csv.open("w", newline="")))
            self.log.writerow(csv_fields.split(","))
        self.start = time.monotonic()

    def timing_summary(self, sim_time):
        elapsed = time.monotonic() - self.start
        return f"Simulated {sim_time:.2f}s in {elapsed:.2f}s ({sim_time / elapsed:.2f}x realtime)"

    def display(self, data, view, lookat_xy, v, w, status, *, record=True, preview=True):
        self.observer.lookat[:] = [*lookat_xy, 0.13]
        self.renderer.update_scene(data, camera=self.observer)
        scene = cv2.cvtColor(self.renderer.render(), cv2.COLOR_RGB2BGR)
        panel = np.hstack([scene, view])
        cv2.rectangle(panel, (0, 0), (2*IMAGE_WIDTH, 28), (30, 30, 30), -1)
        # 以累计仿真时长 / 运行耗时显示实时倍率。点选目标的暂停已从 start 扣除。
        rate = data.time / (time.monotonic() - self.start)
        for x, label in [(8, f"{data.time:.1f}s  {rate:.2f}x RT   v {v:+.2f} m/s   yaw {w:+.2f} rad/s"),
                         (IMAGE_WIDTH+8, f"Head camera   {status}")]:
            cv2.putText(panel, label, (x, 20), cv2.FONT_HERSHEY_SIMPLEX,
                        .52, (255, 255, 255), 1, cv2.LINE_AA)
        if record and self.writer:
            self.writer.write(panel)
        if self.show and preview:
            cv2.imshow(self.title, panel)
            delay = max(1, round(1000*(self.start + data.time - time.monotonic())))
            if cv2.waitKey(delay) & 255 in (27, ord("q")):
                return False
        return True


def run(args):
    """按照命令行参数运行一次 ArUco 实验。"""
    model, data, policy = make_scene()
    board = MovingBoard(args.seed)
    follower = Follower(model.camera("head_camera").fovy.item(), args.distance)
    errors, bearings = [], []
    visible = frames = 0
    fields = "time,seen,cam_x,cam_y,cam_z,bearing_deg,v_m_s,w_rad_s,truth_range,duck_x,duck_y,tag_x,tag_y"

    with ExitStack() as stack:
        output = FrameOutput(args, stack, model, "Microduck | ArUco", fields)
        for rgb in head_frames(args.seconds, output.renderer, model, data, policy, board):
            pos, pixels = follower.observe(rgb)
            v, w, angle = follower.command(pos)
            set_velocity(policy, v, w)

            # 真值只用于评分和绘制全局视角，控制器只能使用头部图像。
            eye = data.camera("head_camera").xpos
            torso = data.body("trunk_base").xpos
            actual = np.linalg.norm(board.xy - eye[:2])
            frames += 1
            visible += int(pos is not None)
            if data.time >= 3:
                errors.append(abs(actual - args.distance))
                if pos is not None:
                    bearings.append(abs(math.degrees(angle)))
            if output.log:
                output.log.writerow([data.time, int(pos is not None), *(pos if pos is not None else [""]*3),
                                     math.degrees(angle), v, w, actual, *torso[:2], *board.xy])
            if args.video or args.show:
                view = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                if pixels is not None:
                    cv2.polylines(view, [pixels.astype(np.int32)], True, (40, 240, 70), 2)
                status = "LOST" if pos is None else f"z {pos[2]:.2f} m   turn {math.degrees(angle):+.1f} deg"
                if not output.display(data, view, 0.7*torso[:2] + 0.3*board.xy, v, w, status):
                    break

    print(f"{output.timing_summary(data.time)} | detected {visible}/{frames} frames")
    if errors:
        print(f"After 3s: mean absolute distance error {np.mean(errors):.3f} m")
    if bearings:
        print(f"Mean absolute filtered bearing on detected frames {np.mean(bearings):.1f} deg")
