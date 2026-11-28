"""Qt controls for switching wlan0 between station and hotspot modes."""

import json
from pathlib import Path
import sys
import time

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from hotspot import ADDRESS, PASSWORD, PORT, RUNTIME, SSID, write_atomic


class HotspotSettings(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.mode = "unavailable"
        self.password = ""
        self.clients = []
        self.requested = ""
        self.deadline = 0
        self.next_probe = 0
        self.error = ""
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self.refresh)
        self.probe = QProcess(self)
        self.probe.finished.connect(self.probe_finished)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(mode=self.mode, ready=self.mode != "unavailable",
                    busy=bool(self.requested) or self.mode in ("starting-ap", "returning-sta"),
                    ssid=SSID, password=self.password, address=ADDRESS,
                    url=f"http://{ADDRESS}:{PORT}/", clients=self.clients,
                    message=self.error or ("热点启动失败，已切回客户端模式" if self.mode == "failed" else ""))

    @pyqtSlot(bool)
    def set_active(self, active):
        if active:
            self.next_probe = 0
            self.timer.start()
            self.refresh()
        else:
            self.timer.stop()

    @pyqtSlot(bool)
    def set_hotspot(self, enabled):
        if self.state["busy"] or not self.state["ready"]:
            return
        mode = "ap" if enabled else "sta"
        if mode == self.mode:
            return
        try:
            write_atomic(RUNTIME / "request", mode + "\n")
        except OSError:
            self.error = "无法提交 Wi-Fi 模式切换"
        else:
            self.error = ""
            self.requested = mode
            self.deadline = time.monotonic() + 14
        self.changed.emit()

    def refresh(self):
        previous = (self.mode, self.requested, self.error)
        try:
            mode = (RUNTIME / "state").read_text().strip()
        except OSError:
            mode = "unavailable"
        if mode != self.mode:
            self.mode = mode
            self.clients = []
            if mode == "ap":
                try:
                    self.password = PASSWORD.read_text().strip()
                except OSError:
                    self.password = ""
                self.next_probe = 0
            elif self.probe.state() != QProcess.NotRunning:
                self.probe.kill()
        now = time.monotonic()
        if self.requested and mode in (self.requested, "failed"):
            self.requested = ""
        elif self.requested and now >= self.deadline:
            self.requested = ""
            self.error = "切换等待超时，请检查 Wi-Fi 状态"
        if mode == "ap" and now >= self.next_probe and self.probe.state() == QProcess.NotRunning:
            self.next_probe = now + 3
            self.probe.start(sys.executable, [str(Path(__file__).with_name("hotspot.py")), "probe"])
        if previous != (self.mode, self.requested, self.error):
            self.changed.emit()

    def probe_finished(self, code, _exit_status):
        data = bytes(self.probe.readAllStandardOutput())
        if self.mode != "ap":
            return
        try:
            if code:
                raise ValueError()
            self.clients = json.loads(data)
            self.error = ""
        except ValueError:
            self.error = "暂时无法读取热点设备，请稍候"
            self.clients = []
        self.changed.emit()

    def shutdown(self):
        if self.probe.state() != QProcess.NotRunning:
            self.probe.kill()
            self.probe.waitForFinished(1000)
