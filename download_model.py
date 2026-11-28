"""Download the pre-trained YOLOv4-tiny model (COCO, 80 classes) for the
OpenCV DNN vision engine.

Run once:
    python download_model.py

Files land in models/:
    yolov4-tiny.cfg       (~13 KB)
    yolov4-tiny.weights   (~23 MB)

If download fails (network restrictions), the system still runs with the
built-in motion-heuristic fallback; the dashboard labels the active engine.
"""
from __future__ import annotations

import os
import sys

import requests

from flowsense import config


def download(url: str, dest: str) -> bool:
    print(f"Downloading {os.path.basename(dest)} ...")
    try:
        with requests.get(url, stream=True, timeout=60, allow_redirects=True) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length", 0))
            done = 0
            tmp = dest + ".part"
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1 << 16):
                    if chunk:
                        f.write(chunk)
                        done += len(chunk)
                        if total:
                            print(f"\r  {done/1e6:6.1f}/{total/1e6:.1f} MB", end="", flush=True)
            print()
            os.replace(tmp, dest)
        return os.path.getsize(dest) > 10_000
    except Exception as exc:
        print(f"  FAILED: {exc}")
        return False


def main() -> int:
    ok = True
    for key, url in config.MODEL_URLS.items():
        dest = config.YOLO_CFG if key == "cfg" else config.YOLO_WEIGHTS
        if os.path.exists(dest) and os.path.getsize(dest) > 10_000:
            print(f"[skip] {os.path.basename(dest)} already present")
            continue
        ok = download(url, dest) and ok
    if ok:
        print("\nModel ready. Start the system with:  python app.py")
        return 0
    print("\nModel download incomplete. The app will use the motion fallback.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
