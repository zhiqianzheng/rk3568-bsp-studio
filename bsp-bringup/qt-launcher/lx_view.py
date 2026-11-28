"""Show the SD-only X11 session inside the existing framebuffer launcher."""
import mmap
import os
from pathlib import Path
import struct
import subprocess
import sys

from PyQt5.QtCore import QProcess, QRectF, QTimer, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage
from PyQt5.QtQuick import QQuickPaintedItem

APP_DIR = Path(__file__).resolve().parent
STORAGE = ["/bin/sh", str(APP_DIR / "lx-storage")]


class LxView(QQuickPaintedItem):
    changed = pyqtSignal()
    sessions = set()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = self.mapping = None
        self.image = QImage()
        self.message = ""
        self.last_pixels = None
        self.resolver = QProcess(self)
        self.resolver.finished.connect(self.song_ready)
        self.timer = QTimer(self, interval=120)
        self.timer.timeout.connect(self.refresh)

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.message

    @pyqtProperty(bool, notify=changed)
    def running(self):
        return self.process is not None

    @pyqtSlot(bool)
    def foreground(self, visible):
        self.timer.setInterval(self.frame_interval if visible else 1000)
        if visible:
            self.refresh()

    @pyqtSlot(str)
    def start(self, app):
        self.launch(app, "")

    def play_song(self, title):
        if self.resolver.state() != QProcess.NotRunning:
            self.resolver.kill()
            self.resolver.waitForFinished(1000)
        self.resolver.start(sys.executable, [str(APP_DIR / "lx_song.py"), title])

    def song_ready(self, code, status):
        uri = bytes(self.resolver.readAllStandardOutput()).decode().strip()
        if code or status != QProcess.NormalExit or not uri.startswith("lxmusic://music/"):
            return
        if self.running:
            self.eventInput("playURI", uri)
        else:
            self.launch("music", uri)
            if self.running:
                self.foreground(False)

    def launch(self, app, uri):
        if self.process:
            return
        if app not in ("music", "bilibili"):
            return
        self.title = "哔哩哔哩" if app == "bilibili" else "落雪音乐"
        self.frame_interval = 50 if app == "bilibili" else 120
        self.timer.setInterval(self.frame_interval)
        self.message = f"正在从 SD 卡启动{self.title}…"
        self.changed.emit()
        self.frame = Path(f"/dev/lx-session/frame-{app}/Xvfb_screen0")
        try:
            if not self.sessions:
                subprocess.run(STORAGE + ["acquire"], check=True)
            self.frame.unlink(missing_ok=True)
            self.process = subprocess.Popen(["unshare", "--mount", "--propagation", "private",
                "--pid", "--fork", "--kill-child", "/bin/sh", str(APP_DIR / "lx-session"), app, uri],
                stdin=subprocess.PIPE, start_new_session=True)
        except (OSError, subprocess.SubprocessError):
            if not self.sessions:
                subprocess.run(STORAGE + ["release"])
            self.message = f"{self.title}启动失败，请检查 SD 卡。"
            self.changed.emit()
            return
        self.sessions.add(self)
        self.changed.emit()
        self.timer.start()

    def refresh(self):
        if self.process is None:
            return
        if self.process.poll() is not None:
            self.stop()
            self.message = f"{self.title}已退出，请确认 SD 卡已插好。"
            self.changed.emit()
            return
        if not self.isVisible():
            return
        if self.mapping is None:
            try:
                with self.frame.open("rb") as stream:
                    header_bytes = stream.read(100)
                    if len(header_bytes) != 100:
                        return
                    header = struct.unpack(">25I", header_bytes)
                    header_size, version, pixmap_format, depth, width, height = header[:6]
                    stride = header[12]
                    colors = header[19]
                    offset = header_size + colors * 12
                    # Xvfb allocates the file before publishing its XWD color table.
                    # A partial header would shift every row for this entire session.
                    if ((version, pixmap_format, depth, width, height, header[11], stride)
                            != (7, 2, 24, 1024, 600, 32, 4096) or header_size < 100
                            or offset + height * stride != os.fstat(stream.fileno()).st_size):
                        return
                    self.mapping = mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ)
                    self.offset = offset
            except FileNotFoundError:
                return
        pixels = self.mapping[self.offset:]
        if pixels == self.last_pixels:
            return
        if len(pixels) == 1024 * 600 * 4:
            self.last_pixels = pixels
            self.image = QImage(pixels, 1024, 600, 4096, QImage.Format_RGB32).copy()
            if self.message:
                self.message = ""
                self.changed.emit()
            self.update()

    def paint(self, painter):
        if not self.image.isNull():
            painter.drawImage(QRectF(0, 0, self.width(), self.height()), self.image)

    @pyqtSlot(str, str)
    def eventInput(self, command, args):
        if self.process and command in ("down", "up", "wheel", "key", "text", "search", "playURI"):
            try:
                self.process.stdin.write((command + " " + args.replace("\n", "") + "\n").encode())
                self.process.stdin.flush()
            except BrokenPipeError:
                pass

    @pyqtSlot()
    def stop(self):
        if self.resolver.state() != QProcess.NotRunning:
            self.resolver.kill()
            self.resolver.waitForFinished(1000)
        self.timer.stop()
        self.last_pixels = None
        if self.process:
            if self.process.poll() is None:
                self.process.stdin.close()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
            self.process.wait()
            self.process.stdin.close()
            self.process = None
            self.sessions.discard(self)
            if not self.sessions:
                subprocess.run(STORAGE + ["release"])
            self.changed.emit()
        if self.mapping:
            self.mapping.close()
            self.mapping = None
        self.image = QImage()
        self.update()
