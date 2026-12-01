"""Zero-copy RK3568 hardware vision pipeline controller (V4L2 DMA-BUF -> RGA2 -> RKNN + MPP H.264)."""
import json
import mmap
import os
from pathlib import Path
import struct
import subprocess

from PyQt5.QtCore import QObject, QProcess, QRectF, Qt, QTimer, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage
from PyQt5.QtQuick import QQuickPaintedItem

from ai_labels import COCO

APP_DIR = Path(__file__).resolve().parent
PIPELINE_BIN = APP_DIR / "vision-pipeline" / "rk_vision_pipeline"
RGA_MOD = APP_DIR / "vision-pipeline" / "rk_rga_mod.ko"
SHM_PATH = Path("/dev/shm/rk_vision_preview")
SHM_MAGIC = 0x524B5650
SHM_HEADER_SIZE = 4096


class VisionShmPreview(QQuickPaintedItem):
    """Zero-pipe shared-memory preview rendered from double-buffered RGA2 BGRA8888 output."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._fd = None
        self._mm = None
        self._last_seq = 0
        self._image = QImage()
        self._active = False
        self._timer = QTimer(self)
        self._timer.setInterval(33)  # ~30 FPS UI refresh
        self._timer.timeout.connect(self._poll_shm)

    @pyqtSlot()
    def start(self):
        self._active = True
        self._last_seq = 0
        self._timer.start()

    @pyqtSlot()
    def stop(self):
        self._active = False
        self._timer.stop()
        self._close_shm()
        self._image = QImage()
        self.update()

    def shutdown(self):
        self.stop()

    def _close_shm(self):
        if self._mm is not None:
            try:
                self._mm.close()
            except Exception:
                pass
            self._mm = None
        if self._fd is not None:
            try:
                os.close(self._fd)
            except OSError:
                pass
            self._fd = None

    def _open_shm(self):
        if self._mm is not None:
            return True
        if not SHM_PATH.exists():
            return False
        try:
            sz = SHM_PATH.stat().st_size
            if sz < SHM_HEADER_SIZE + 640 * 480 * 4 * 2:
                return False
            self._fd = os.open(str(SHM_PATH), os.O_RDONLY)
            self._mm = mmap.mmap(self._fd, sz, access=mmap.ACCESS_READ)
            return True
        except OSError:
            self._close_shm()
            return False

    def _poll_shm(self):
        if not self._active:
            return
        if not self._open_shm():
            return
        try:
            magic, width, height, stride, frame_bytes, active_slot, seq = struct.unpack_from(
                "<IIIIIIQ", self._mm, 0
            )
            if magic != SHM_MAGIC or seq == 0 or seq == self._last_seq:
                return
            if active_slot not in (0, 1) or width == 0 or height == 0:
                return
            offset = SHM_HEADER_SIZE + active_slot * frame_bytes
            raw = self._mm[offset:offset + frame_bytes]
            self._image = QImage(raw, width, height, stride, QImage.Format_RGB32).copy()
            self._last_seq = seq
            self.update()
        except Exception:
            self._close_shm()

    def paint(self, painter):
        if self._image.isNull():
            return
        pw, ph = self.width(), self.height()
        iw, ih = self._image.width(), self._image.height()
        if pw <= 0 or ph <= 0 or iw <= 0 or ih <= 0:
            return
        scale = min(pw / iw, ph / ih)
        dw, dh = iw * scale, ih * scale
        dx, dy = (pw - dw) / 2.0, (ph - dh) / 2.0
        painter.drawImage(QRectF(dx, dy, dw, dh), self._image)


class VisionPipeline(QObject):
    changed = pyqtSignal()
    clipSaved = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self._proc = QProcess(self)
        self._proc.readyReadStandardOutput.connect(self._read_stdout)
        self._proc.readyReadStandardError.connect(self._read_stderr)
        self._proc.finished.connect(self._on_finished)
        self._proc.errorOccurred.connect(self._on_error)
        self._buf = b""
        self._stderr_tail = ""
        self._running = False
        self._status = "就绪 · V4L2 DMA-BUF → RGA2 → RKNN + MPP H.264"
        self._state = {
            "width": 640,
            "height": 480,
            "cap_fps": 0.0,
            "npu_fps": 0.0,
            "npu_ms": 0.0,
            "rga_npu_ms": 0.0,
            "rga_prev_ms": 0.0,
            "mpp_ms": 0.0,
            "bitrate_kbps": 0.0,
            "ring_sec": 0.0,
            "ring_frames": 0,
            "ring_bytes": 0,
            "recording_post": False,
            "clips_saved": 0,
            "last_clip": "",
            "sd_card": False,
            "clip_dir": "",
            "auto_trigger": False,
            "rtsp_port": 8554,
            "http_port": 8555,
            "rtsp_clients": 0,
            "http_clients": 0,
        }
        self._detections = []
        self._clips = []
        self._last_clip_msg = ""

    @pyqtProperty(bool, notify=changed)
    def running(self):
        return self._running

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self._status

    @pyqtProperty("QVariantMap", notify=changed)
    def metrics(self):
        return self._state

    @pyqtProperty("QVariantList", notify=changed)
    def detections(self):
        return self._detections

    @pyqtProperty(str, notify=changed)
    def detectionSummary(self):
        if not self._detections:
            return "未检测到目标"
        return "\n".join(d.get("label", "") for d in self._detections)

    @pyqtProperty("QStringList", notify=changed)
    def clips(self):
        return self._clips

    @pyqtProperty(str, notify=changed)
    def lastClipMessage(self):
        return self._last_clip_msg

    def _ensure_rga_driver(self):
        if Path("/dev/rga").exists():
            return True
        if RGA_MOD.is_file():
            busybox = APP_DIR / "bin" / "busybox"
            cmd = [str(busybox), "insmod", str(RGA_MOD)] if busybox.is_file() else ["insmod", str(RGA_MOD)]
            subprocess.run(cmd, check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Path("/dev/rga").exists()

    @pyqtSlot()
    def start(self):
        self.startMode("pipeline", True, 0.3262, 0.1400, 0.6563, 0.8400)

    @pyqtSlot(str, bool, float, float, float, float)
    def startMode(self, mode, npu_enabled, x, y, w, h):
        if self._proc.state() != QProcess.NotRunning:
            self._proc.write(f"SET_NPU {1 if npu_enabled else 0}\n".encode())
            self._proc.write(f"VIEWPORT {x:.4f} {y:.4f} {w:.4f} {h:.4f} {mode}\n".encode())
            return
        if not PIPELINE_BIN.is_file():
            self._status = "未找到硬件管线程序"
            self.changed.emit()
            return
        if not self._ensure_rga_driver():
            self._status = "RGA2 驱动 (/dev/rga) 未就绪"
            self.changed.emit()
            return
        if not Path("/dev/mpp_service").exists():
            self._status = "MPP 硬编驱动 (/dev/mpp_service) 未就绪"
            self.changed.emit()
            return
        self._buf = b""
        self._stderr_tail = ""
        self._detections = []
        self._running = True
        self._status = "正在启动零拷贝管线 (RGA2 + RKNN + MPP)…" if npu_enabled else "正在启动硬件摄像头管线 (RGA2 + MPP H.264)…"
        self.changed.emit()
        args = [
            "--rtsp-port", "8554",
            "--http-port", "8555",
            "--mode", mode or "pipeline",
            "--viewport", f"{x:.4f},{y:.4f},{w:.4f},{h:.4f}",
        ]
        if not npu_enabled:
            args.append("--no-npu")
        self._proc.start(str(PIPELINE_BIN), args)

    @pyqtSlot()
    def stop(self):
        if self._proc.state() == QProcess.NotRunning:
            if self._running:
                self._running = False
                self._status = "已停止"
                self.changed.emit()
            return
        self._proc.write(b"QUIT\n")
        self._proc.closeWriteChannel()
        if not self._proc.waitForFinished(1500):
            self._proc.kill()
            self._proc.waitForFinished(500)
        self._running = False
        self._detections = []
        self._status = "已停止"
        self.changed.emit()

    @pyqtSlot()
    def triggerClip(self):
        if self._proc.state() == QProcess.Running:
            self._proc.write(b"TRIGGER manual\n")
            self._last_clip_msg = "已触发取证：正在截取前 10s + 后 5s H.264…"
            self.changed.emit()

    @pyqtSlot()
    def triggerClipNow(self):
        if self._proc.state() == QProcess.Running:
            self._proc.write(b"TRIGGER_NOW instant\n")
            self._last_clip_msg = "正在即时导出环形缓冲至 SD 卡 MP4…"
            self.changed.emit()

    @pyqtSlot()
    def toggleAutoTrigger(self):
        if self._proc.state() == QProcess.Running:
            nxt = not bool(self._state.get("auto_trigger", False))
            self._proc.write(f"AUTO_TRIGGER {1 if nxt else 0}\n".encode())
            self._state["auto_trigger"] = nxt
            self.changed.emit()

    def _read_stderr(self):
        data = bytes(self._proc.readAllStandardError()).decode(errors="replace")
        self._stderr_tail = (self._stderr_tail + data)[-1000:]

    def _read_stdout(self):
        self._buf += bytes(self._proc.readAllStandardOutput())
        lines = self._buf.split(b"\n")
        self._buf = lines.pop()
        updated = False
        for raw in lines:
            text = raw.decode(errors="replace").strip()
            if not text.startswith("{"):
                continue
            try:
                msg = json.loads(text)
            except json.JSONDecodeError:
                continue
            ev = msg.get("event")
            if ev == "ready":
                self._status = "零拷贝管线运行中"
                updated = True
            elif ev == "status":
                for k in self._state:
                    if k in msg:
                        self._state[k] = msg[k]
                dets = []
                for d in msg.get("detections", []):
                    cn = COCO.get(d.get("label", ""), d.get("label", "目标"))
                    dets.append({
                        "label": f"{cn} {float(d.get('score', 0)):.0%}",
                        "x": float(d.get("x", 0)),
                        "y": float(d.get("y", 0)),
                        "w": float(d.get("w", 0)),
                        "h": float(d.get("h", 0)),
                    })
                self._detections = dets
                if "clips" in msg:
                    self._clips = list(msg["clips"])
                self._status = (
                    f"运行中 · {self._state['cap_fps']:.1f} FPS | "
                    f"NPU {self._state['npu_ms']:.1f} ms | MPP {self._state['mpp_ms']:.1f} ms"
                )
                updated = True
            elif ev == "clip":
                if msg.get("ok"):
                    kb = msg.get("bytes", 0) / 1024.0
                    self._last_clip_msg = (
                        f"已存盘 {msg.get('file', '')} "
                        f"({msg.get('duration_sec', 0):.1f}s, {kb:.0f} KB, 写入 {msg.get('write_ms', 0):.0f} ms)"
                    )
                    self.clipSaved.emit(self._last_clip_msg)
                else:
                    self._last_clip_msg = "录像导出失败（缓冲不足或存储不可写）"
                updated = True
        if updated:
            self.changed.emit()

    def _on_finished(self, code, _status):
        self._read_stdout()
        self._read_stderr()
        was_running = self._running
        self._running = False
        self._detections = []
        if was_running and code != 0:
            self._status = f"管线退出 (code={code}): {self._stderr_tail.strip().splitlines()[-1] if self._stderr_tail.strip() else ''}"
        self.changed.emit()

    def _on_error(self, _err):
        self._running = False
        self._status = "无法启动硬件视觉管线"
        self.changed.emit()

    def shutdown(self):
        self.stop()
