#!/usr/bin/env python3
"""Recognize hand gestures in images and report landmark bounds for Qt."""
import argparse
import json
from math import ceil, floor
from pathlib import Path
import sys
from time import monotonic_ns

import mediapipe as mp
from mediapipe.tasks.python import BaseOptions
from mediapipe.tasks.python.vision import GestureRecognizer, GestureRecognizerOptions, RunningMode

parser = argparse.ArgumentParser()
parser.add_argument("image", nargs="?", type=Path)
parser.add_argument("--stream", action="store_true")
parser.add_argument("--boxes", action="store_true")
args = parser.parse_args()
if args.image is None and not args.stream:
    parser.error("an image path or --stream is required")
model_path = Path(__file__).with_name("gesture_recognizer.task")
options = GestureRecognizerOptions(
    base_options=BaseOptions(model_asset_path=str(model_path)), num_hands=2,
    running_mode=RunningMode.VIDEO if args.stream else RunningMode.IMAGE
)


def hand_bounds(landmarks, width, height):
    x = [point.x * width for point in landmarks]
    y = [point.y * height for point in landmarks]
    padding = max(max(x) - min(x), max(y) - min(y)) * 0.10
    return (
        max(0, floor(min(x) - padding)), max(0, floor(min(y) - padding)),
        min(width, ceil(max(x) + padding)), min(height, ceil(max(y) + padding)),
    )


def recognize(recognizer, path, timestamp=None):
    image = mp.Image.create_from_file(str(path))
    if timestamp is None:
        result = recognizer.recognize(image)
    else:
        result = recognizer.recognize_for_video(image, timestamp)
    if not result.gestures:
        print("No hand gesture detected")
    for gestures, landmarks in zip(result.gestures, result.hand_landmarks):
        if not gestures or not landmarks:
            continue
        category = gestures[0]
        if args.boxes or args.stream:
            left, top, right, bottom = hand_bounds(landmarks, image.width, image.height)
            if left < right and top < bottom:
                print(f"{category.category_name} @ ({left} {top} {right} {bottom}) {category.score:.3f}")
                print("HAND " + json.dumps([[round(p.x, 5), round(p.y, 5)] for p in landmarks]))
        else:
            print(f"{category.category_name}: {category.score:.3f}")


with GestureRecognizer.create_from_options(options) as recognizer:
    if args.stream:
        print("FRAME_READY", flush=True)
        timestamp = -1
        for line in sys.stdin:
            status = 0
            try:
                timestamp = max(timestamp + 1, monotonic_ns() // 1_000_000)
                recognize(recognizer, line.rstrip("\r\n"), timestamp)
            except (OSError, ValueError, RuntimeError) as error:
                print(error, file=sys.stderr, flush=True)
                status = 1
            print(f"FRAME_END {status}", flush=True)
    else:
        recognize(recognizer, args.image)
