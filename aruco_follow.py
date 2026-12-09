"""Microduck 跟随实验的命令行入口。单位：米、秒、弧度。"""
import argparse
import math
from pathlib import Path

from microduck.simulation import run


def parse_args():
    """读取并检查命令行参数。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7, help="目标运动的随机种子")
    parser.add_argument("--seconds", type=float, default=30., help="仿真时长")
    parser.add_argument("--distance", type=float, default=.55, help="期望跟随距离（米）")
    parser.add_argument("--show", action="store_true", help="实时显示画面，按 q 或 Esc 退出")
    parser.add_argument("--video", type=Path, help="可选：保存 MP4 视频的路径")
    parser.add_argument("--csv", type=Path, help="可选：保存 CSV 日志的路径")
    args = parser.parse_args()
    if not all(math.isfinite(x) and x > 0 for x in (args.seconds, args.distance)):
        parser.error("seconds and distance must be positive and finite")
    return args


if __name__ == "__main__":
    run(parse_args())
