"""头部相机 YOLO 检测、ByteTrack 轨迹以及单实例选择。"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass(frozen=True)
class Track:
    track_id: int
    class_id: int
    class_name: str
    xyxy: tuple[float, float, float, float]
    confidence: float

    @property
    def center(self):
        x1, y1, x2, y2 = self.xyxy
        return ((x1 + x2) / 2, (y1 + y2) / 2)

    @property
    def width(self):
        return self.xyxy[2] - self.xyxy[0]

    @property
    def height(self):
        return self.xyxy[3] - self.xyxy[1]


class HeadCameraMotion:
    """用稀疏光流估计两帧间画面中心的位移，补偿步行造成的相机晃动。"""

    method = "sparseOptFlow"

    def __init__(self):
        from ultralytics.trackers.utils.gmc import GMC

        self.flow = GMC(method=self.method, downscale=1)

    def apply(self, frame, boxes):
        warp = self.flow.apply(frame, boxes)
        height, width = frame.shape[:2]
        center = np.array([width / 2, height / 2])
        # ByteTrack 状态包含宽高比和高度。仅平移中心，保留原框的比例。
        shift = np.eye(2, 3)
        shift[:, 2] = warp[:, :2] @ center + warp[:, 2] - center
        return shift


class YoloTracker:
    """一个实例处理一路连续的 RGB 帧。模型只检测指定类别。"""

    def __init__(self, weights, target_class, imgsz=480, device="cpu", conf=0.06):
        # 保持 ArUco 仿真和选择逻辑独立于 torch / ultralytics。
        from ultralytics import YOLO

        self.model = YOLO(str(weights))
        names = self.model.names
        requested = str(target_class).strip().casefold()
        matching = [idx for idx, name in names.items()
                    if requested in (name.casefold(), str(idx))]
        if not matching:
            choices = ", ".join(names.values())
            raise ValueError(f"Unknown target class {target_class!r}. Available classes: {choices}")
        self.class_id = matching[0]
        self.class_name = names[self.class_id]
        self.imgsz = imgsz
        self.device = device
        self.conf = conf
        self.motion = HeadCameraMotion()
        self.tracker_config = str(Path(__file__).with_name("bytetrack_head.yaml"))
        self.model.add_callback("on_predict_batch_start", self._set_camera_motion)

    def _set_camera_motion(self, predictor):
        # Ultralytics 在 on_predict_start 建立 ByteTrack，接着处理本批的首帧。
        predictor.trackers[0].gmc = self.motion

    def track(self, rgb):
        """每帧更新 ByteTrack，只返回此帧观察到且已分配 ID 的框。"""
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        result = self.model.track(bgr, persist=True, tracker=self.tracker_config,
                                  classes=[self.class_id], conf=self.conf, imgsz=self.imgsz,
                                  device=self.device, verbose=False)[0]
        if result.boxes is None or not result.boxes.is_track:
            return []
        boxes = result.boxes.cpu().numpy()
        return [Track(int(track_id), self.class_id, self.class_name,
                      tuple(map(float, box)), float(score))
                for track_id, box, score in zip(boxes.id, boxes.xyxy, boxes.conf)]


class TargetLock:
    """首次选定后只认该轨迹 ID。丢失时等待，避免自动跟错同类物体。"""

    def __init__(self, selection="center", track_id=None):
        if selection not in ("center", "leftmost", "rightmost", "click"):
            raise ValueError(f"Unknown target selection: {selection}")
        if track_id is not None and track_id < 1:
            raise ValueError("Track ID must be positive")
        self.selection = selection
        self.locked_id = track_id

    def update(self, tracks, image_width):
        if self.locked_id is not None:
            return next((track for track in tracks if track.track_id == self.locked_id), None)
        if not tracks or self.selection == "click":
            return None

        def priority(track):
            cx = track.center[0]
            if self.selection == "leftmost":
                return cx, track.track_id
            if self.selection == "rightmost":
                return -cx, track.track_id
            return abs(cx - image_width / 2), track.track_id

        chosen = min(tracks, key=priority)
        self.locked_id = chosen.track_id
        return chosen

    def pick_at(self, tracks, x, y):
        """在画面上选择框，重叠处优先较小的框。点击空白保留原选择。"""
        hits = [t for t in tracks if t.xyxy[0] <= x <= t.xyxy[2]
                and t.xyxy[1] <= y <= t.xyxy[3]]
        if not hits:
            return None
        chosen = min(hits, key=lambda t: (t.width * t.height, t.track_id))
        self.locked_id = chosen.track_id
        return chosen


def draw_tracks(view_bgr, tracks, locked_id):
    """画出候选框与 ID，绿色高亮当前跟随对象。"""
    for track in tracks:
        x1, y1, x2, y2 = map(round, track.xyxy)
        selected = track.track_id == locked_id
        color = (70, 235, 70) if selected else (0, 190, 255)
        cv2.rectangle(view_bgr, (x1, y1), (x2, y2), color, 3 if selected else 1)
        label = f"#{track.track_id} {track.class_name} {track.confidence:.2f}"
        if selected:
            label += " LOCK"
        # 顶部留空给主循环绘制的状态栏。
        (text_width, _), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.47, 1)
        tx = min(x1, max(0, view_bgr.shape[1] - text_width - 2))
        ty = max(y1 - 4, 44)
        cv2.putText(view_bgr, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX,
                    0.47, (25, 25, 25), 3, cv2.LINE_AA)
        cv2.putText(view_bgr, label, (tx, ty), cv2.FONT_HERSHEY_SIMPLEX,
                    0.47, color, 1, cv2.LINE_AA)
