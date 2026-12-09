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


def run(args):
    """按照命令行参数运行一次实验。"""
    model, data, policy = make_scene()
    board = MovingBoard(args.seed)
    follower = Follower(model.camera("head_camera").fovy.item(), args.distance)
    observer = mj.MjvCamera()
    observer.distance, observer.azimuth, observer.elevation = 1.55, 115, -20
    errors, bearings = [], []
    visible = frames = 0
    start = time.monotonic()

    with ExitStack() as stack:
        renderer = stack.enter_context(mj.Renderer(model, IMAGE_HEIGHT, IMAGE_WIDTH))
        if args.video:
            writer = cv2.VideoWriter(str(args.video), cv2.VideoWriter_fourcc(*"mp4v"),
                                     1/(VISION_STEPS*CONTROL_DT),
                                     (2*IMAGE_WIDTH, IMAGE_HEIGHT))
            if not writer.isOpened():
                raise RuntimeError("Cannot open output video")
            stack.callback(writer.release)
        if args.show:
            stack.callback(cv2.destroyAllWindows)
        if args.csv:
            log = csv.writer(stack.enter_context(args.csv.open("w", newline="")))
            log.writerow("time,seen,cam_x,cam_y,cam_z,bearing_deg,v_m_s,w_rad_s,truth_range,duck_x,duck_y,tag_x,tag_y".split(","))

        for tick in range(math.ceil(args.seconds / CONTROL_DT)):
            board.update(data.time, data)
            mj.mj_forward(model, data)
            if tick % VISION_STEPS == 0:
                renderer.update_scene(data, camera="head_camera")
                rgb = renderer.render()
                pos, pixels = follower.observe(rgb)
                v, w, angle = follower.command(pos)
                with redirect_stdout(StringIO()):
                    policy.set_vel_cmd(v, 0., w)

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
                if args.csv:
                    log.writerow([data.time, int(pos is not None), *(pos if pos is not None else [""]*3),
                                  math.degrees(angle), v, w, actual, *torso[:2], *board.xy])
                if args.video or args.show:
                    view = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                    if pixels is not None:
                        cv2.polylines(view, [pixels.astype(np.int32)], True, (40, 240, 70), 2)
                    observer.lookat[:] = [*(0.7*torso[:2] + 0.3*board.xy), 0.13]
                    renderer.update_scene(data, camera=observer)
                    scene = cv2.cvtColor(renderer.render(), cv2.COLOR_RGB2BGR)
                    status = "LOST" if pos is None else f"z {pos[2]:.2f} m   turn {math.degrees(angle):+.1f} deg"
                    panel = np.hstack([scene, view])
                    cv2.rectangle(panel, (0, 0), (2*IMAGE_WIDTH, 28), (30, 30, 30), -1)
                    for x, label in [(8, f"{data.time:.1f}s   v {v:+.2f} m/s   yaw {w:+.2f} rad/s"),
                                     (IMAGE_WIDTH+8, f"Head camera   {status}")]:
                        cv2.putText(panel, label, (x, 20), cv2.FONT_HERSHEY_SIMPLEX,
                                    .52, (255, 255, 255), 1, cv2.LINE_AA)
                    if args.video:
                        writer.write(panel)
                    if args.show:
                        cv2.imshow("Microduck | ArUco", panel)
                        delay = max(1, round(1000*(start + data.time - time.monotonic())))
                        if cv2.waitKey(delay) & 255 in (27, ord("q")):
                            break
            policy.apply_action(policy.infer())
            mj.mj_step(model, data, nstep=4)

    print(f"Simulated {data.time:.2f}s | detected {visible}/{frames} frames")
    if errors:
        print(f"After 3s: mean absolute distance error {np.mean(errors):.3f} m")
    if bearings:
        print(f"Mean absolute filtered bearing on detected frames {np.mean(bearings):.1f} deg")
