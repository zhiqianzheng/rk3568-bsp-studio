"""Run sample or continuous board inference outside the Qt event loop."""
from pathlib import Path
import json
import re
from tempfile import TemporaryDirectory
from time import monotonic

from PyQt5.QtCore import QObject, QProcess, QTimer, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImageReader

from ai_labels import COCO, GESTURES


AI_DIR = Path("/opt/edge-ai")
TASKS = ("yolo", "gesture", "voice")
LABELS = ("YOLOv8n · NPU", "MediaPipe · CPU", "Zipformer 中英 · CPU")
SAMPLES = (AI_DIR / "yolov8/model/bus.jpg", AI_DIR / "gesture/thumb_up.jpg")
GESTURE_NPU_MODEL = AI_DIR / "gesture/hagrid-yolov10n.rknn"
DETECTION = re.compile(r"(.+) @ \((-?\d+) (-?\d+) (-?\d+) (-?\d+)\) ([\d.]+)")


class AiRunner(QObject):
    changed = pyqtSignal()
    filesChanged = pyqtSignal()
    liveResult = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.process = QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.process.readyReadStandardOutput.connect(self.read_output)
        self.process.readyReadStandardError.connect(self.read_errors)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.timed_out)
        self.work = TemporaryDirectory(prefix="rk-ai-")
        self.snapshot = Path(self.work.name) / "camera.jpg"
        self.message = "Choose a model and run a sample"
        self.result = ""
        self.image = QUrl()
        self.boxes = []
        self.task = 0
        self.streaming = False
        self.running = False
        self.interrupted = ""
        self.ready = False
        self.frame_started = None
        self.last_frame = None
        self.frame_size = (0, 0)
        self.output_bytes = b""
        self.errors = ""
        self.lines = []
        self.files = []
        self.use_gesture_npu = GESTURE_NPU_MODEL.is_file()

    @pyqtProperty(bool, notify=changed)
    def busy(self):
        return self.running

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.message

    @pyqtProperty(str, notify=changed)
    def output(self):
        return self.result

    @pyqtProperty(QUrl, notify=changed)
    def preview(self):
        return self.image

    @pyqtProperty("QVariantList", notify=liveResult)
    def detections(self):
        return self.boxes

    @pyqtProperty("QStringList", notify=filesChanged)
    def recordings(self):
        return self.files

    @pyqtProperty(bool, constant=True)
    def gestureNpuAvailable(self):
        return GESTURE_NPU_MODEL.is_file()

    @pyqtProperty(bool, notify=changed)
    def gestureNpu(self):
        return self.use_gesture_npu

    @pyqtSlot()
    def toggleGestureEngine(self):
        if not self.running and self.gestureNpuAvailable:
            self.use_gesture_npu = not self.use_gesture_npu
            self.clear()

    @pyqtSlot()
    def refreshFiles(self):
        self.files = sorted(p.name for p in (AI_DIR / "voice").glob("*")
                            if p.suffix.lower() == ".wav" and p.name != "test_zh.wav" and p.is_file())
        self.filesChanged.emit()

    @pyqtSlot()
    def clear(self):
        if self.running:
            return
        self.message = "Choose an input"
        self.result = ""
        self.image = QUrl()
        self.boxes = []
        self.changed.emit()
        self.liveResult.emit()

    @pyqtSlot(int, str)
    def run(self, index, recording):
        if self.running or not 0 <= index < len(TASKS):
            return
        if recording and (index != 2 or recording not in self.files):
            self.complete("Refresh the WAV file list.")
            return
        source = str(AI_DIR / "voice" / recording) if recording else ""
        if index == 1 and not self.use_gesture_npu:
            source = "--sample-boxes"
        self.start(index, source, False)

    @pyqtSlot(int)
    def runLive(self, index):
        if not self.running and index in (0, 1):
            self.start(index, "--stream", True)

    def start(self, index, source, streaming):
        self.clear()
        self.task = index
        self.streaming = streaming
        self.interrupted = ""
        self.output_bytes = b""
        self.errors = ""
        self.lines = []
        self.ready = False
        self.frame_started = None
        self.last_frame = None
        if not (AI_DIR / "run-demo.sh").is_file():
            self.complete("Models unavailable. Check the TF card.")
            return

        self.running = True
        label = "HaGRID · NPU" if index == 1 and self.use_gesture_npu else LABELS[index]
        self.message = ("Loading " if streaming else "Running ") + label + "…"
        self.changed.emit()
        self.timer.start(45000 if streaming else 120000)
        if index == 2:
            self.process.start("/usr/bin/python3", [str(Path(__file__).with_name("voice_stream.py")),
                               "--wav", source or str(AI_DIR / "voice/test_zh.wav")])
            return
        command = "gesture-npu" if index == 1 and self.use_gesture_npu else TASKS[index]
        arguments = [str(AI_DIR / "run-demo.sh"), command]
        if source:
            arguments.append(source)
        self.process.start("/bin/sh", arguments)

    @pyqtSlot(QObject)
    def submitFrame(self, camera):
        if not self.ready or self.frame_started is not None or self.interrupted:
            return
        image = camera.image
        if image.isNull() or image.cacheKey() == self.last_frame:
            return
        if not image.save(str(self.snapshot), "JPEG", 82):
            self.stop("Could not prepare camera frame.")
            return
        self.last_frame = image.cacheKey()
        self.frame_size = (image.width(), image.height())
        self.frame_started = monotonic()
        self.lines.clear()
        self.timer.start(15000)
        self.process.write((str(self.snapshot) + "\n").encode())

    def read_errors(self):
        data = bytes(self.process.readAllStandardError()).decode(errors="replace")
        self.errors = (self.errors + data)[-2000:]

    def read_output(self):
        # Text has ASCII line delimiters. Decode only complete lines.
        data = bytes(self.process.readAllStandardOutput())
        self.output_bytes += data
        lines = self.output_bytes.split(b"\n")
        self.output_bytes = lines.pop()
        for raw in lines:
            line = raw.decode(errors="replace").strip()
            if not self.streaming:
                self.lines.append(line)
            elif line == "FRAME_READY":
                if not self.interrupted:
                    self.timer.stop()
                    self.ready = True
                    self.message = "Waiting for camera…"
                    self.changed.emit()
            elif line.startswith("FRAME_END "):
                self.end_frame(line == "FRAME_END 0")
            elif DETECTION.fullmatch(line) or line.startswith("HAND "):
                self.lines.append(line)

    def end_frame(self, success):
        if self.frame_started is None or self.interrupted:
            return
        elapsed = monotonic() - self.frame_started
        self.frame_started = None
        self.timer.stop()
        if not success:
            self.stop("Live inference failed.")
            return
        self.set_result(self.lines)
        self.message = f"Live · inference {elapsed * 1000:.0f} ms"
        self.changed.emit()
        self.liveResult.emit()

    def set_result(self, lines):
        if self.task == 2:
            self.result = " ".join(lines).strip() or "No speech recognized."
            return

        names = COCO if self.task == 0 else GESTURES
        width, height = self.frame_size
        self.boxes = []
        labels = []
        for line in lines:
            if line.startswith("HAND ") and self.boxes:
                points = json.loads(line[5:])
                if len(points) == 21:
                    self.boxes[-1]["points"] = points
                continue
            match = DETECTION.fullmatch(line)
            if not match:
                continue
            name, left, top, right, bottom, score = match.groups()
            label = f"{names.get(name, '未知类别')} {float(score):.0%}"
            labels.append(label)
            if width > 0 and height > 0:
                left, top, right, bottom = map(int, (left, top, right, bottom))
                self.boxes.append({"label": label, "x": left / width, "y": top / height,
                                   "w": (right - left) / width, "h": (bottom - top) / height})
        empty = "未检测到目标" if self.task == 0 else "未检测到手势"
        self.result = "\n".join(labels) or empty

    def finished(self, code, exit_status):
        self.read_output()
        self.read_errors()
        self.output_bytes = b""
        if self.interrupted:
            self.complete(self.interrupted)
        elif code or exit_status != QProcess.NormalExit or self.streaming:
            self.result = self.errors.strip()[-650:]
            self.complete("Model process stopped.")
        else:
            if self.task < 2:
                sample = SAMPLES[self.task]
                size = QImageReader(str(sample)).size()
                self.frame_size = (size.width(), size.height())
                self.image = QUrl.fromLocalFile(str(sample))
            self.set_result(self.lines)
            print(f"AI {TASKS[self.task]} completed", flush=True)
            self.complete("Done", keep_boxes=True)

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.complete("Could not start the model runner")

    def complete(self, message, keep_boxes=False):
        self.timer.stop()
        self.running = False
        self.ready = False
        if not keep_boxes:
            self.boxes = []
        self.message = message
        self.changed.emit()
        self.liveResult.emit()

    def stop(self, message):
        if self.process.state() == QProcess.NotRunning:
            return
        self.interrupted = message
        self.ready = False
        if self.streaming:
            self.process.closeWriteChannel()
            self.timer.start(2500)
        else:
            self.process.kill()

    def timed_out(self):
        if not self.interrupted:
            self.interrupted = "Timed out"
        self.process.kill()

    @pyqtSlot()
    def cancel(self):
        self.stop("Stopped")

    def shutdown(self):
        self.cancel()
        if self.process.state() != QProcess.NotRunning and not self.process.waitForFinished(1500):
            self.process.kill()
            self.process.waitForFinished(500)
        self.work.cleanup()
