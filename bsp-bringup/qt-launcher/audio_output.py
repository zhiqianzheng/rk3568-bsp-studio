"""Monitor J15 HP_PLUG_IN_DET (GPIO0_B0) and drive the RK809 playback mixer."""
import fcntl
import math
import os
from pathlib import Path
import struct
import sys
import subprocess

from PyQt5.QtCore import QProcess, QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

APP = Path(__file__).resolve().parent
PREF = Path("/var/lib/rk3568-audio/volume")


class AudioOutput(QObject):
    changed = pyqtSignal()

    def __init__(self, parent):
        super().__init__(parent)
        self.fd = None
        self.pending = self.inserted = None
        self.route = None
        self.label = "检测中"
        self.mode_file = PREF.with_name("output")
        try:
            self.mode = self.mode_file.read_text().strip()
        except OSError:
            self.mode = "auto"
        self.sink = None
        self.bt = QProcess(self)
        self.bt.finished.connect(self.bluetooth_ready)
        self.bt_address = ""
        self.bt_error = ""
        if self.mode == "bluetooth":
            QTimer.singleShot(1500, self.connect_bluetooth)
        try:
            self.level = max(0, min(100, int(PREF.read_text())))
        except (OSError, ValueError):
            self.level = 45
        self.last = self.level or 45
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        if not self.level and self.mode != "bluetooth":
            self.pactl_initial_mute()

    def pactl_initial_mute(self):
        try:
            self.pactl("set-sink-mute", "board", "1")
        except (OSError, subprocess.SubprocessError):
            # 启动时板载输出还会由 DAC 衰减至最低音量。
            pass

    def read_pin(self):
        if self.fd is None:
            # GPIO chardev v1: request bank 0, offset 8, input only.
            request = bytearray(struct.pack("=64II64s32sIi", 8, *([0]*63), 1,
                                            b"", b"headphone-detect", 1, -1))
            with open("/dev/gpiochip0", "rb", buffering=0) as chip:
                fcntl.ioctl(chip, 0xc16cb403, request)
            self.fd = struct.unpack_from("=i", request, len(request)-4)[0]
            os.set_inheritable(self.fd, False)
        value = bytearray(64)
        fcntl.ioctl(self.fd, 0xc040b408, value)
        return bool(value[0])

    def poll(self):
        try:
            sample = self.read_pin()
            if sample != self.pending:
                self.pending = sample
                return
            if sample != self.inserted or self.route is None:
                self.inserted = sample
                self.apply()
        except OSError:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.pending = self.route = None
            self.report("耳机检测异常")

    def report(self, label):
        if label != self.label:
            self.label = label
            self.changed.emit()

    def apply(self):
        if self.inserted is None:
            return
        bluetooth = self.mode == "bluetooth"
        headphones = self.mode == "headphones" or (self.mode == "auto" and self.inserted)
        # 切换到蓝牙才关闭板载通路。播放中临时静音要保留耳机时钟和 DAC 通路。
        route = "OFF" if bluetooth else ("HP_NO_MIC" if headphones else "SPK")
        try:
            if route != self.route:
                subprocess.run([str(APP/"audio-route"), "/dev/snd/controlC0", "Playback Path", route],
                               check=True, timeout=1, stdout=subprocess.DEVNULL)
            if not bluetooth:
                gain = 0
                if self.level:
                    gain = max(0, min(252, round(252 + 20*math.log10(self.level/100)/0.375)))
                subprocess.run(["/usr/bin/amixer", "-q", "-c", "0", "cset", "name=DAC Playback Volume",
                                f"{gain},{gain}"], check=True, timeout=1)
            self.route = route
            self.report((self.bt_error or ("蓝牙" if self.sink == "wireless" else "蓝牙连接中…"))
                        if bluetooth else ("耳机" if headphones else "板载扬声器"))
        except (OSError, subprocess.SubprocessError):
            self.route = None
            self.report("音频切换失败")

    def pactl(self, *args):
        return subprocess.check_output([str(APP / "mixer/pactl"), *args], text=True, timeout=3).strip()

    def switch_sink(self, name):
        self.pactl("set-default-sink", name)
        for row in self.pactl("list", "short", "sink-inputs").splitlines():
            self.pactl("move-sink-input", row.split()[0], name)
        self.sink = name
        if name == "wireless":
            self.pactl("set-sink-volume", name, f"{self.level}%")
        self.pactl("set-sink-mute", name, "0" if self.level else "1")

    def connect_bluetooth(self):
        self.bt_error = ""
        if self.bt.state() == QProcess.NotRunning:
            self.bt.start(sys.executable, [str(APP / "music_bluetooth.py"), "--connect"])
        self.apply()

    def bluetooth_ready(self, code, status):
        device = bytes(self.bt.readAllStandardOutput()).decode().strip()
        if self.mode != "bluetooth":
            return
        try:
            if not device.startswith("bluealsa:"):
                raise ValueError("蓝牙未连接，请点蓝牙重试")
            sinks = [r.split()[1] for r in self.pactl("list", "short", "sinks").splitlines()]
            if "wireless" not in sinks:
                self.pactl("load-module", "module-alsa-sink", "sink_name=wireless",
                           "device=" + device, "tsched=0", "rate=44100", "channels=2")
            self.switch_sink("wireless")
        except ValueError as exc:
            self.bt_error = str(exc)
        except (OSError, subprocess.SubprocessError):
            self.bt_error = "蓝牙输出失败，请点蓝牙重试"
        self.apply()

    @pyqtProperty(str, notify=changed)
    def selected(self):
        return self.mode

    @pyqtSlot(str)
    def select(self, mode):
        if mode not in ("speaker", "headphones", "bluetooth"):
            return
        self.mode = mode
        if mode == "bluetooth":
            self.connect_bluetooth()
        else:
            try:
                self.switch_sink("board")
            except (OSError, subprocess.SubprocessError):
                self.report("切换板载声卡失败")
                return
            self.apply()
        try:
            self.mode_file.parent.mkdir(exist_ok=True)
            self.mode_file.write_text(mode)
        except OSError as exc:
            print(f"保存输出设备失败：{exc}", flush=True)
        self.changed.emit()

    @pyqtProperty(int, notify=changed)
    def volume(self):
        return self.level

    @pyqtProperty(str, notify=changed)
    def output(self):
        return self.label

    @pyqtSlot(int)
    def setVolume(self, value):
        self.level = max(0, min(100, value))
        if self.level:
            self.last = self.level
        self.apply()
        try:
            if self.sink == "wireless" and self.mode == "bluetooth":
                self.pactl("set-sink-volume", "wireless", f"{self.level}%")
            self.pactl("set-sink-mute", self.sink or "board", "0" if self.level else "1")
        except (OSError, subprocess.SubprocessError):
            self.report("调整输出音量失败")
        try:
            PREF.parent.mkdir(exist_ok=True)
            tmp = PREF.with_suffix(".tmp")
            tmp.write_text(str(self.level))
            tmp.replace(PREF)
        except OSError as exc:
            print(f"保存音量失败：{exc}", flush=True)
        self.changed.emit()

    @pyqtSlot()
    def mute(self):
        self.setVolume(0 if self.level else self.last)
