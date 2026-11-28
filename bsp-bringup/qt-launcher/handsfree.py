"""Codex 页面的持续拾音和耳机线控检测。"""
from collections import deque
from difflib import SequenceMatcher
from pathlib import Path
import re
import time
from PyQt5.QtCore import QObject, QProcess, QTimer
from PyQt5.QtNetwork import QLocalSocket


class HandsFree(QObject):
    def __init__(self, voice):
        super().__init__(voice)
        self.voice = voice
        self.enabled = self.manual = False
        self.source = None
        self.partial = ""
        self.followups = []
        self.recent = deque(maxlen=12)
        self.capture = QProcess(self)
        self.capture.readyReadStandardOutput.connect(self.read)
        self.capture.readyReadStandardError.connect(self.capture.readAllStandardError)
        self.capture.finished.connect(self.lost)
        self.capture.errorOccurred.connect(self.lost)
        self.retry = QTimer(self, interval=1500, singleShot=True)
        self.retry.timeout.connect(self.start)
        self.hook = QTimer(self, interval=25)
        self.hook.timeout.connect(self.check_hook)
        self.adc = None
        self.baseline = 0
        self.held = self.started_by_hook = False
        self.start_on_release = False
        self.edge_count = 0

    def live(self):
        return self.enabled and not self.manual and self.voice.active

    def start(self):
        if not self.live() or self.capture.state() != QProcess.NotRunning:
            return
        from codex_voice import APP
        self.switch_source()
        mic = "Hands Free Mic" if self.voice.headset else "Main Mic"
        self.capture.start("/bin/sh", [str(APP / "codex-voice-audio"), "listen", mic])
        self.voice.changed.emit()

    def switch_source(self):
        if not self.live():
            return
        v = self.voice
        dest = v.remote if v.accelerate and v.remote.state() == QLocalSocket.ConnectedState else v.decoder
        if self.source is dest:
            return
        self.cancel_segment()
        if dest is v.decoder:
            v.warm_decoder()
        self.source = dest
        v.utterance += 1
        dest.write(v.packet(b"L"))

    def cancel_segment(self):
        if self.source is not None and self.source.isOpen():
            self.source.write(self.voice.packet(b"C"))
        self.source = None
        self.partial = ""

    def stop(self):
        self.retry.stop()
        self.held = self.started_by_hook = self.start_on_release = False
        self.baseline = self.edge_count = 0
        self.cancel_segment()
        self.followups.clear()
        if self.capture.state() != QProcess.NotRunning:
            self.capture.kill()
            self.capture.waitForFinished(800)
        self.retry.stop()
        self.voice.changed.emit()

    def lost(self, *_):
        self.cancel_segment()
        if self.live():
            self.voice.status = "麦克风未就绪，正在重试…"
            self.retry.start()
            self.voice.changed.emit()

    def read(self):
        data = bytes(self.capture.readAllStandardOutput())
        if not data or not self.live():
            return
        self.switch_source()
        if self.source.bytesToWrite() > 192000:
            # 识别器异常阻塞时舍弃积压音频，避免过时的话被发送。
            self.cancel_segment()
            return
        self.source.write(self.voice.packet(b"D", data))

    @staticmethod
    def normalized(text):
        return "".join(re.findall(r"[\w]", text.lower()))

    def heard(self, text, final):
        self.partial = "" if final else text
        self.voice.changed.emit()
        if not final or not text:
            return
        value = self.normalized(text)
        now = time.monotonic()
        spoken = "".join(words for until, words in self.recent if until > now)
        if spoken and value:
            match = SequenceMatcher(None, value, spoken, autojunk=False)
            if value in spoken or sum(block.size for block in match.get_matching_blocks()) >= .66 * len(value):
                return
        v = self.voice
        if v.phase in ("synthesizing", "playing"):
            v.stop_audio()
        self.followups.append(text)
        self.drain()

    def drain(self):
        if self.live() and self.followups and not self.voice.awaiting_reply and self.voice.phase == "idle":
            text = " ".join(self.followups)
            self.followups.clear()
            self.voice.submit(text)

    def check_hook(self):
        # J15 麦克风按键经分压接 SARADC 通道 1。仅在线控模式接收动作。
        if not self.voice.active or not self.manual or not self.enabled:
            return
        if not self.voice.headphone_inserted():
            if self.started_by_hook:
                self.voice.stop_audio()
            self.baseline = self.edge_count = 0
            self.held = self.started_by_hook = self.start_on_release = False
            return
        if not self.adc:
            for name in Path("/sys/bus/iio/devices").glob("iio:device*/name"):
                if "saradc" in name.read_text().lower():
                    self.adc = name.with_name("in_voltage1_raw")
                    break
        if not self.adc:
            return
        try:
            value = int(self.adc.read_text())
        except (OSError, ValueError):
            self.adc = None
            return
        self.baseline = max(self.baseline, value)
        if self.baseline < 60:
            return
        down = value < self.baseline * (.50 if self.held else .25)
        self.edge_count = self.edge_count + 1 if down != self.held else 0
        if self.edge_count < 2:
            return
        self.edge_count = 0
        self.held = down
        if down:
            self.start_on_release = False
            if self.started_by_hook and self.voice.phase == "recording" and self.voice.headset:
                self.started_by_hook = False
                self.voice.finish_recording()
            elif self.voice.phase == "idle":
                if self.voice.headset:
                    # 四段耳麦中键按住时 MIC 被拉低，在释放沿开始采样。
                    self.start_on_release = True
                else:
                    self.voice.start_recording()
                    self.started_by_hook = self.voice.phase == "recording"
        elif self.start_on_release:
            self.start_on_release = False
            self.voice.start_recording()
            self.started_by_hook = self.voice.phase == "recording"
            if self.started_by_hook:
                self.voice.status = "正在用耳麦录音，再点线控键发送"
                self.voice.changed.emit()
        elif self.started_by_hook and not self.voice.headset:
            self.started_by_hook = False
            self.voice.finish_recording()
