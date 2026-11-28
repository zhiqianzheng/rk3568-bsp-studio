#!/bin/sh
set -eu

base=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
export LD_LIBRARY_PATH="$base${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
task=${1:-}
if [ "$#" -gt 0 ]; then shift; fi
input=${1:-}
case "$task" in
    yolo)
        case "$input" in
            "") input=model/bus.jpg ;;
            --stream) ;;
            /*) ;;
            *) input="$PWD/$input" ;;
        esac
        cd "$base/yolov8"
        exec ./rknn_yolov8_demo model/yolov8n-rk3568-int8.rknn "$input"
        ;;
    gesture)
        export PYTHONPATH="$base/$task/python"
        if [ "$input" = "--sample-boxes" ]; then
            exec python3 "$base/gesture/recognize.py" "$base/gesture/thumb_up.jpg" --boxes
        fi
        exec python3 "$base/gesture/recognize.py" "${input:-$base/gesture/thumb_up.jpg}"
        ;;
    gesture-npu)
        case "$input" in
            "") input="$base/gesture/thumb_up.jpg" ;;
            --stream|/*) ;;
            *) input="$PWD/$input" ;;
        esac
        cd "$base/gesture"
        exec "$base/yolov8/rknn_yolov8_demo" hagrid-yolov10n.rknn "$input" gesture-labels.txt
        ;;
    voice)
        export PYTHONPATH="$base/$task/python"
        exec python3 "$base/voice/transcribe.py" "${input:-$base/voice/test_zh.wav}"
        ;;
    capture)
        exec python3 "$base/capture.py" "${input:-$base/camera.jpg}"
        ;;
    *)
        echo "Usage: $0 {yolo|gesture|gesture-npu|voice|capture} [path]" >&2
        exit 2
        ;;
esac
