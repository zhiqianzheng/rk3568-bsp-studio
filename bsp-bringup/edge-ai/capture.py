#!/usr/bin/env python3
"""Capture an RGB preview frame from the existing OV8858 pipeline."""
import argparse
import os
from pathlib import Path
import signal
import subprocess

from PyQt5.QtGui import QImage


def interrupted(_signal, _frame):
    raise SystemExit(1)


signal.signal(signal.SIGTERM, interrupted)
parser = argparse.ArgumentParser()
parser.add_argument("destination", type=Path)
args = parser.parse_args()
devices = Path("/sys/class/video4linux")
mainpath = next((entry.parent for entry in devices.glob("video*/name")
                 if entry.read_text().strip() == "rkisp_mainpath"), None)
if mainpath is None:
    raise SystemExit("rkisp_mainpath is unavailable")
params = ["/opt/qt-launcher/camera-frames", f"/dev/{mainpath.name}", "-"]
sensors = [entry.parent for entry in devices.glob("v4l-subdev*/name")
           if "ov8858" in entry.read_text().lower()]
if len(sensors) == 1 and os.getenv("QT_LAUNCHER_CAMERA_AIQ") != "1":
    params.append(f"/dev/{sensors[0].name}")
width, height = 640, 480
with subprocess.Popen(params, stdout=subprocess.PIPE) as stream:
    try:
        for _ in range(16):
            frame = stream.stdout.read(width * height * 4)
            if len(frame) != width * height * 4:
                raise SystemExit("Camera did not return a complete frame")
        image = QImage(frame, width, height, QImage.Format_RGB32)
        if not image.save(str(args.destination)):
            raise SystemExit(f"Could not save {args.destination}")
    finally:
        if stream.poll() is None:
            stream.terminate()
            try:
                stream.wait(timeout=1)
            except subprocess.TimeoutExpired:
                stream.kill()
