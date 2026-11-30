"""Learn and replay the J14 receiver's NEC scancodes through Linux rc-core."""
import fcntl
import json
import os
from pathlib import Path
import struct
from threading import Thread
from time import monotonic_ns

from PyQt5.QtCore import QObject, QSettings, QSocketNotifier, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from nec_timing import NecTimingDecoder

KEYS = ("1", "2", "3", "4", "5", "6", "7", "8", "9", "*", "0", "#", "↑", "←", "OK", "→", "↓")
DIRECTIONS = {"↑", "↓", "←", "→"}
DESKTOP_KEYS = DIRECTIONS | {"OK", "#", "0", "*"}
PROTOCOLS = {9: "NEC", 10: "NECX", 11: "NEC32"}
TEST_CODE = (9, 0x34A5)
# Linux uapi/linux/lirc.h: timestamp, flags, protocol, Linux keycode, scancode.
SCANCODE = struct.Struct("=QHHIQ")
MODE_SCANCODE = struct.pack("=I", 8)
MODE_PULSE_SPACE = struct.pack("=I", 4)
PULSE_SPACE = struct.Struct("=I")
SET_REC_MODE = 0x40046912
SET_SEND_MODE = 0x40046911
SET_DUTY_CYCLE = 0x40046915
REPEAT = 2


def endpoint(node):
    for rc in Path("/sys/class/rc").glob("rc[0-9]*"):
        if (rc / "device/of_node").resolve().name == node:
            for lirc in Path("/sys/class/lirc").glob("lirc[0-9]*"):
                if rc.resolve() in lirc.resolve().parents:
                    return rc, Path("/dev") / lirc.name
    raise OSError("驱动未就绪")


def display_code(code):
    return f"{PROTOCOLS[code[0]]}  0x{code[1]:04X}"


class InfraredRemote(QObject):
    changed = pyqtSignal()
    sendFinished = pyqtSignal(str)
    keyPressed = pyqtSignal(str)
    speechDisabled = pyqtSignal()
    navigationRequested = pyqtSignal(str)
    navigationReleased = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.settings = QSettings("rk3568", "infrared-remote")
        self.bindings = {}
        try:
            saved = json.loads(self.settings.value("keys", "{}", type=str))
            if isinstance(saved, dict):
                for key, pair in saved.items():
                    if (key in KEYS and isinstance(pair, list) and len(pair) == 2
                            and all(type(v) is int for v in pair) and pair[0] in PROTOCOLS
                            and 0 <= pair[1] <= 0xFFFFFFFF):
                        self.bindings[key] = tuple(pair)
        except (ValueError, TypeError):
            pass
        self.speech_enabled = self.settings.value("announce-keys", True, type=bool)
        self.navigation_enabled = self.settings.value("desktop-navigation", True, type=bool)
        self.next_move = 0
        self.page_open = False
        self.active = False
        self.fd = None
        self.notifier = None
        self.timing = NecTimingDecoder()
        self.timing_fd = None
        self.timing_notifier = None
        self.timing_owns_press = False
        self.tx = None
        self.rx_status = self.tx_status = ""
        self.selected = "OK"
        self.learning = self.held = self.sending = False
        self.last = None
        self.frame_time = 0
        self.count = self.repeats = 0
        self.note = ""
        self.worker = None
        self.release = QTimer(self, singleShot=True, interval=185)
        self.release.timeout.connect(self._released)
        self.sendFinished.connect(self._sent)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(rx=self.rx_status, tx=self.tx_status, canReceive=self.fd is not None,
                    canSend=self.tx is not None and not self.sending, sending=self.sending,
                    selected=self.selected, learning=self.learning, learned=list(self.bindings),
                    bound=display_code(self.bindings[self.selected]) if self.selected in self.bindings else "",
                    last=display_code(self.last) if self.last else "", lastKey=self._key_for(self.last), held=self.held,
                    speechEnabled=self.speech_enabled, navigationEnabled=self.navigation_enabled,
                    presses=self.count, repeats=self.repeats, note=self.note)

    def _key_for(self, pair):
        return next((key for key, value in self.bindings.items() if value == pair), "")

    def _update_listening(self):
        wanted = self.page_open or (bool(self.bindings) and (self.speech_enabled or self.navigation_enabled))
        if wanted != self.active or (self.page_open and self.fd is None):
            self.set_active(wanted)
        else:
            self.changed.emit()

    @pyqtSlot(bool)
    def set_page_open(self, opened):
        self.page_open = opened
        if not opened and self.learning:
            self.learning = False
            self.note = ""
        self._update_listening()

    @pyqtSlot(bool)
    def set_speech_enabled(self, enabled):
        if enabled == self.speech_enabled:
            return
        self.settings.setValue("announce-keys", enabled)
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            self.note = "播报设置保存失败"
            self.changed.emit()
            return
        self.speech_enabled = enabled
        if not enabled:
            self.speechDisabled.emit()
        self._update_listening()

    @pyqtSlot(bool)
    def set_navigation_enabled(self, enabled):
        if enabled == self.navigation_enabled:
            return
        self.settings.setValue("desktop-navigation", enabled)
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            self.note = "桌面遥控设置保存失败"
        else:
            self.navigation_enabled = enabled
            self.next_move = 0
            if not enabled:
                self.navigationReleased.emit(True)
        self._update_listening()

    def _close_timing(self):
        if self.timing_notifier is not None:
            self.timing_notifier.setEnabled(False)
            self.timing_notifier.deleteLater()
            self.timing_notifier = None
        if self.timing_fd is not None:
            os.close(self.timing_fd)
            self.timing_fd = None
        self.timing.reset()
        self.timing_owns_press = False

    def _open_timing(self, device):
        # LIRC gives each open file its own queue and receive mode.
        try:
            self.timing_fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
            fcntl.ioctl(self.timing_fd, SET_REC_MODE, MODE_PULSE_SPACE)
            self.timing_notifier = QSocketNotifier(self.timing_fd, QSocketNotifier.Read, self)
            self.timing_notifier.activated.connect(self._read_timing)
        except OSError:
            self._close_timing()

    def _close_rx(self):
        self._close_timing()
        if self.notifier is not None:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.release.stop()
        if self.held:
            self.navigationReleased.emit(True)
        self.learning = self.held = False
        self.frame_time = 0
        self.next_move = 0

    @pyqtSlot(bool)
    def set_active(self, active):
        self.active = active
        self._close_rx()
        self.tx = None
        self.note = ""
        if active:
            try:
                rc, device = endpoint("ir-receiver")
                protocols = rc / "protocols"
                if "[nec]" not in protocols.read_text().split():
                    protocols.write_text("+nec\n")
                self.fd = os.open(device, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC)
                fcntl.ioctl(self.fd, SET_REC_MODE, MODE_SCANCODE)
                self.notifier = QSocketNotifier(self.fd, QSocketNotifier.Read, self)
                self.notifier.activated.connect(self._read)
                self._open_timing(device)
                self.rx_status = f"接收就绪 · {device.name}"
            except OSError as exc:
                self._close_rx()
                self.rx_status = f"接收失败 · {exc}"
            try:
                _, self.tx = endpoint("ir-transmitter")
                self.tx_status = f"发射就绪 · {self.tx.name}"
            except OSError as exc:
                self.tx_status = f"发射失败 · {exc}"
        self.changed.emit()

    def _save(self, bindings):
        self.settings.setValue("keys", json.dumps(bindings, ensure_ascii=False))
        self.settings.sync()
        if self.settings.status() != QSettings.NoError:
            self.note = "按键设置保存失败"
            return False
        self.bindings = bindings
        return True

    @pyqtSlot(str)
    def select_key(self, key):
        if key in KEYS:
            self.selected = key
            self.learning = False
            self.note = ""
            self.changed.emit()

    @pyqtSlot()
    def learn(self):
        if self.fd is not None and not self.sending:
            self.next_move = 0
            self.learning = not self.learning
            self.note = f"请短按遥控器上的「{self.selected}」" if self.learning else "已取消学习"
            self.changed.emit()

    @pyqtSlot()
    def forget(self):
        if self.selected in self.bindings and not self.learning:
            saved = self.bindings.copy()
            del saved[self.selected]
            if self._save(saved):
                self.note = f"已解除「{self.selected}」的绑定"
            self.changed.emit()

    def _frame(self, timestamp, flags, proto, code):
        if proto not in PROTOCOLS:
            return
        pair = (proto, code)
        navigation = ""
        if flags & REPEAT:
            if pair != self.last or not self.frame_time or not 0 < timestamp - self.frame_time < 220_000_000:
                return
            self.repeats += 1
            if self.next_move and timestamp >= self.next_move:
                key = self._key_for(pair)
                if key in DIRECTIONS:
                    navigation = key
                self.next_move = timestamp + 150_000_000
        else:
            if self.held:
                self.navigationReleased.emit(False)
            self.count += 1
            self.last = pair
            self.next_move = 0
            key = self._key_for(pair)
            was_learning = self.learning
            if self.learning:
                if key and key != self.selected:
                    self.note = f"收到「{key}」，请短按「{self.selected}」"
                elif self._save({**self.bindings, self.selected: pair}):
                    self.learning = False
                    key = self.selected
                    self.note = f"已保存「{self.selected}」"
            if self.speech_enabled and key:
                self.keyPressed.emit(key)
            if self.navigation_enabled and not was_learning and key in DESKTOP_KEYS:
                navigation = key
                if key in DIRECTIONS:
                    self.next_move = timestamp + 400_000_000
        self.frame_time = timestamp
        self.held = True
        self.release.start()
        if navigation:
            self.navigationRequested.emit(navigation)

    def _read(self, _fd):
        if _fd != self.fd or not self.active:
            return
        try:
            data = os.read(self.fd, 32 * SCANCODE.size)
            if not data or len(data) % SCANCODE.size:
                raise OSError("接收设备数据中断")
            for ts, flags, proto, _keycode, code in SCANCODE.iter_unpack(data):
                if flags & REPEAT and self.timing_owns_press:
                    # rc-core may still associate a repeat with an older key.
                    continue
                if not flags & REPEAT and proto in PROTOCOLS:
                    self.timing_owns_press = False
                self._frame(ts, flags, proto, code)
        except BlockingIOError:
            return
        except OSError as exc:
            self._close_rx()
            self.rx_status = f"接收失败 · {exc}"
        self.changed.emit()

    def _read_timing(self, fd):
        if fd != self.timing_fd or not self.active:
            return
        delivered = False
        try:
            data = os.read(fd, 2048)
            if not data or len(data) % PULSE_SPACE.size:
                raise OSError("接收脉冲中断")
            for (sample,) in PULSE_SPACE.iter_unpack(data):
                frame = self.timing.feed(sample)
                if frame is None:
                    continue
                # Clean frames belong to rc-core. A split space before the
                # trailer makes its NEC state machine reject this packet.
                if not frame.split and not (frame.repeat and self.timing_owns_press):
                    continue
                if not frame.repeat:
                    self.timing_owns_press = True
                self._frame(monotonic_ns(), REPEAT if frame.repeat else 0, 9, frame.code)
                delivered = True
                if fd != self.timing_fd:
                    break
        except BlockingIOError:
            return
        except OSError:
            self._close_timing()
        if delivered:
            self.changed.emit()

    def _released(self):
        self.next_move = 0
        self.timing.repeat_code = None
        self.timing_owns_press = False
        self.held = False
        self.navigationReleased.emit(False)
        self.changed.emit()

    @pyqtSlot(bool)
    def send(self, test):
        pair = TEST_CODE if test else self.bindings.get(self.selected)
        if not self.tx or pair is None or self.sending or self.learning:
            return
        self.sending = True
        self.note = "正在发射…"
        self.changed.emit()
        self.worker = Thread(target=self._write, args=(self.tx, pair), daemon=True)
        self.worker.start()

    def _write(self, device, pair):
        try:
            fd = os.open(device, os.O_WRONLY | os.O_CLOEXEC)
            try:
                fcntl.ioctl(fd, SET_SEND_MODE, MODE_SCANCODE)
                fcntl.ioctl(fd, SET_DUTY_CYCLE, struct.pack("=I", 33))
                frame = SCANCODE.pack(0, 0, pair[0], 0, pair[1])
                if os.write(fd, frame) != len(frame):
                    raise OSError("发射帧写入不完整")
            finally:
                os.close(fd)
            message = f"已送出 {display_code(pair)}"
        except OSError as exc:
            message = f"发射失败 · {exc}"
        self.sendFinished.emit(message)

    @pyqtSlot(str)
    def _sent(self, message):
        self.sending = False
        self.note = message
        self.changed.emit()

    @pyqtSlot()
    def close(self):
        self.set_active(False)
        if self.worker is not None:
            self.worker.join(timeout=1)
