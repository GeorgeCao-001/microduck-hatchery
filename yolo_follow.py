"""在 MuJoCo 中用 YOLO 检测指定类别，用 ByteTrack 锁定并跟随一个实例。"""
import argparse
import math
from pathlib import Path


def parse_args(argv=None):
    from microduck.yolo_scene import DEFAULT_TARGET_SPEED, OBJECT_CLASS, OBJECT_HEIGHT

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="yolo11n.pt", help="YOLO 检测权重名称或本地路径")
    parser.add_argument("--target-class", default=OBJECT_CLASS, help="模型类别名或类别编号")
    parser.add_argument("--device", default="cpu", help="推理设备，如 cpu、mps 或 0")
    parser.add_argument("--imgsz", type=int, default=480, help="YOLO 推理输入尺寸")
    parser.add_argument("--conf", type=float, default=0.06, help="送入 ByteTrack 的最低检测置信度")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--select", choices=("center", "leftmost", "rightmost", "click"),
                        default="center", help="首次选定实例的方式（默认 center）")
    choice.add_argument("--track-id", type=int, help="只跟随本次运行中给定的 ByteTrack ID")
    parser.add_argument("--object-height", type=float, default=OBJECT_HEIGHT, help="目标的真实高度（米），用于单目估距")
    parser.add_argument("--distance", type=float, default=.55, help="期望跟随距离（米）")
    parser.add_argument("--target-speed", type=float, default=DEFAULT_TARGET_SPEED,
                        help="足球沿前进轴的速度（米/仿真秒，默认 %(default)s，0 为静止）")
    parser.add_argument("--seconds", type=float, default=30., help="仿真时长（秒）")
    parser.add_argument("--seed", type=int, default=7, help="目标运动的随机种子")
    parser.add_argument("--show", action="store_true", help="显示预览，在头部画面点击目标框可换目标")
    parser.add_argument("--preview-every", type=int, default=1, metavar="N",
                        help="每 N 个视觉帧刷新一次窗口，默认逐帧显示。跟踪和录像保持 25 Hz")
    parser.add_argument("--video", type=Path, help="可选的 MP4 输出路径")
    parser.add_argument("--csv", type=Path, help="可选的逐帧 CSV 路径")
    args = parser.parse_args(argv)
    if args.select == "click" and not args.show:
        parser.error("--select click 需要 --show")
    if args.preview_every < 1:
        parser.error("--preview-every 必须为正整数")
    if args.track_id is not None and args.track_id < 1:
        parser.error("--track-id 必须为正整数")
    if args.imgsz < 1 or not (0 < args.conf <= 1):
        parser.error("--imgsz 必须为正整数，--conf 范围为 (0, 1]")
    if not math.isfinite(args.target_speed) or args.target_speed < 0:
        parser.error("--target-speed 必须为有限非负数")
    if not all(math.isfinite(x) and x > 0 for x in [args.seconds, args.distance, args.object_height]):
        parser.error("--seconds、--distance 和 --object-height 必须为有限正数")
    return args


if __name__ == "__main__":
    args = parse_args()
    from microduck.yolo_simulation import run
    run(args)
