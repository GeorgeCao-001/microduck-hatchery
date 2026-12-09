"""从实机摄像头定时下载照片，供后续相机标定使用。"""
import time
from pathlib import Path
from urllib.request import ProxyHandler, build_opener

CAMERA_URL = "http://192.168.8.2:8080/frame"


def main():
    """每 3 秒保存一张照片，按 Ctrl+C 停止。"""
    # 每次运行创建一个新文件夹，避免覆盖之前的照片。
    folder = Path(__file__).parent / "calibration_images" / time.strftime("%Y%m%d_%H%M%S")
    folder.mkdir(parents=True, exist_ok=True)

    # 直接连接单板机，不经过系统代理。
    camera = build_opener(ProxyHandler({}))
    number = 1
    print(f"照片保存到：{folder}")
    print("每次拍照后等待 3 秒，按 Ctrl+C 停止。")

    try:
        while True:
            with camera.open(CAMERA_URL, timeout=8) as response:
                photo = response.read()
            filename = folder / f"{number:04d}.png"
            filename.write_bytes(photo)
            print(f"已保存：{filename.name}")
            number += 1
            time.sleep(3)
    except KeyboardInterrupt:
        print("\n拍照结束。")


if __name__ == "__main__":
    main()
