"""用小鸭的头部图像选择、锁定并跟随一个 YOLO 检测目标。"""
import math
import time
from contextlib import ExitStack

import cv2
import numpy as np

from .config import IMAGE_WIDTH, YOLO_VISION_STEPS
from .follower import FollowController
from .simulation import FrameOutput, head_frames, set_velocity
from .yolo_scene import MovingObjects, make_yolo_scene
from .yolo_tracking import TargetLock, YoloTracker, draw_tracks


def box_position(track, K, object_height):
    """用真实高度和像素高度估计相机坐标，假设框包含完整目标。"""
    if track is None or track.height <= 0:
        return None
    cx, cy = track.center
    z = K[1, 1] * object_height / track.height
    return np.array([(cx - K[0, 2]) * z / K[0, 0],
                     (cy - K[1, 2]) * z / K[1, 1], z])


def run(args):
    tracker = YoloTracker(args.model, args.target_class, args.imgsz, args.device, args.conf)
    lock = TargetLock(args.select, args.track_id)
    model, data, policy = make_yolo_scene()
    objects = MovingObjects(args.seed, args.target_speed)
    controller = FollowController(model.camera("head_camera").fovy.item(), args.distance, YOLO_VISION_STEPS)
    fields = ("time,seen,locked_id,visible_ids,cam_x,cam_y,cam_z,bearing_deg,v_m_s,w_rad_s,"
              "duck_x,duck_y,bbox_x1,bbox_y1,bbox_x2,bbox_y2,confidence,"
              "object1_x,object1_y,object2_x,object2_y,eye_x,eye_y")
    frames = visible = 0
    displayed_tracks = []

    def click(event, x, y, flags, param):
        if event == cv2.EVENT_LBUTTONDOWN and x >= IMAGE_WIDTH and y > 28:
            previous_id = lock.locked_id
            lock.pick_at(displayed_tracks, x - IMAGE_WIDTH, y)
            if lock.locked_id != previous_id:
                controller.command(None)  # 新实例从自己的滤波、积分初值开始。

    with ExitStack() as stack:
        output = FrameOutput(args, stack, model, "Microduck | YOLO + ByteTrack", fields, YOLO_VISION_STEPS)
        if args.show:
            cv2.setMouseCallback(output.title, click)
        for rgb in head_frames(args.seconds, output.renderer, model, data, policy, objects, YOLO_VISION_STEPS):
            tracks = tracker.track(rgb)
            preview_due = args.show and frames % args.preview_every == 0
            waiting_for_click = args.select == "click" and lock.locked_id is None and bool(tracks)
            # 世界坐标只用于事后评估和绘制俯视图。
            torso = data.body("trunk_base").xpos
            if args.video or preview_due or waiting_for_click:
                lookat = 0.7 * torso[:2] + 0.3 * objects.positions_xy.mean(axis=0)
            # 首次点选暂停物理时钟，用被点击的这一帧发出第一条跟随指令。
            if waiting_for_click:
                pause_start = time.monotonic()
                preview = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                draw_tracks(preview, tracks, None)
                displayed_tracks = tracks
                keep_open = output.display(data, preview, lookat, 0., 0., "Click a box", record=False)
                while keep_open and lock.locked_id is None:
                    keep_open = (cv2.waitKey(30) & 255) not in (27, ord("q"))
                output.start += time.monotonic() - pause_start
                if not keep_open:
                    break

            chosen = lock.update(tracks, IMAGE_WIDTH)
            pos = box_position(chosen, controller.K, args.object_height)
            v, w, angle = controller.command(pos)
            set_velocity(policy, v, w)
            frames += 1
            visible += int(pos is not None)

            if output.log:
                ids = " ".join(str(t.track_id) for t in tracks)
                output.log.writerow([data.time, int(pos is not None), lock.locked_id, ids,
                                     *(pos if pos is not None else [""]*3), math.degrees(angle),
                                     v, w, *torso[:2], *(chosen.xyxy if chosen else [""]*4),
                                     chosen.confidence if chosen else "", *objects.positions_xy.flat,
                                     *data.camera("head_camera").xpos[:2]])
            if args.video or preview_due:
                view = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
                draw_tracks(view, tracks, lock.locked_id)
                if lock.locked_id is None:
                    status = "Click a box" if args.select == "click" else "Waiting for target"
                elif pos is None:
                    status = f"#{lock.locked_id} LOST - holding"
                else:
                    status = f"#{lock.locked_id}   z {pos[2]:.2f} m   turn {math.degrees(angle):+.1f} deg"
                if preview_due:
                    displayed_tracks = tracks
                if not output.display(data, view, lookat, v, w, status, preview=preview_due):
                    break

    print(f"{output.timing_summary(data.time)} | selected {tracker.class_name}, "
          f"track ID {lock.locked_id} | visible {visible}/{frames} frames")
