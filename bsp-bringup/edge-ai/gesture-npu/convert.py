"""Export the HaGRIDv2 YOLOv10n gesture head for Rockchip's three-scale decoder."""
import argparse
from _codecs import encode
from pathlib import Path
from types import MethodType

import numpy as np
import torch
from ultralytics.nn import tasks
from ultralytics.nn.modules import block, conv, head
from ultralytics.utils import IterableSimpleNamespace, loss, tal
from rknn.api import RKNN


def split_outputs(self, features):
    outputs = []
    for index, feature in enumerate(features):
        outputs.extend((self.cv2[index](feature), self.cv3[index](feature).sigmoid()))
    return tuple(outputs)


def load_model(path):
    # Permit only the module classes and numeric types in the official checkpoint.
    allowed = [
        set, encode, tasks.YOLOv10DetectionModel, torch.nn.Sequential, torch.nn.Conv2d,
        torch.nn.BatchNorm2d, torch.nn.SiLU, torch.nn.ModuleList, torch.nn.Identity,
        torch.nn.MaxPool2d, torch.nn.Upsample, torch.nn.BCEWithLogitsLoss, torch.device,
        conv.Conv, conv.Concat, block.C2f, block.Bottleneck, block.SCDown,
        block.SPPF, block.PSA, block.Attention, block.C2fCIB, block.CIB,
        block.RepVGGDW, block.DFL, head.v10Detect, IterableSimpleNamespace,
        loss.v10DetectLoss, loss.v8DetectionLoss, tal.TaskAlignedAssigner, loss.BboxLoss,
        np.core.multiarray.scalar, np.dtype, type(np.dtype("float64")), type(np.dtype("float32")),
    ]
    torch.serialization.add_safe_globals(allowed)
    checkpoint = torch.load(path, map_location="cpu", weights_only=True)
    return checkpoint.get("ema") or checkpoint["model"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("weights", type=Path)
    parser.add_argument("--size", type=int, default=320)
    parser.add_argument("--dataset", type=Path, help="Calibration image list for INT8 export")
    args = parser.parse_args()
    model = load_model(args.weights).float().eval()
    labels = model.names
    target = args.weights.parent
    (target / "gesture-labels.txt").write_text("\n".join(labels[i] for i in range(len(labels))) + "\n")
    detect = model.model[-1]
    detect.forward = MethodType(split_outputs, detect)
    onnx = target / "hagrid-yolov10n.onnx"
    torch.set_num_threads(4)
    with torch.no_grad():
        torch.onnx.export(
            model, torch.zeros(1, 3, args.size, args.size), str(onnx),
            input_names=["images"], output_names=[
                f"{kind}{stride}" for stride in (8, 16, 32) for kind in ("boxes", "scores")
            ], opset_version=12,
        )

    rknn = RKNN(verbose=False)
    try:
        if rknn.config(mean_values=[[0, 0, 0]], std_values=[[255, 255, 255]], target_platform="rk3568"):
            raise SystemExit("RKNN configuration failed")
        if rknn.load_onnx(model=str(onnx)):
            raise SystemExit("ONNX import failed")
        if rknn.build(do_quantization=args.dataset is not None,
                      dataset=str(args.dataset.resolve()) if args.dataset else None):
            raise SystemExit("RKNN build failed")
        precision = "int8" if args.dataset else "fp16"
        if rknn.export_rknn(str(target / f"hagrid-yolov10n-rk3568-{precision}.rknn")):
            raise SystemExit("RKNN export failed")
    finally:
        rknn.release()


if __name__ == "__main__":
    main()
