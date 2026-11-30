"""Nestopia libretro frontend that renders into the current Qt Quick window."""

import ctypes as C
import hashlib
import fcntl
import os
from pathlib import Path
import shutil
from struct import Struct
import subprocess
import tempfile
import time

from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtQuick import QQuickPaintedItem

APP_DIR = Path(__file__).resolve().parent
ROM_DIR = Path("/var/lib/rk3568-games/roms")
SAVE_DIR = ROM_DIR.parent / "saves"
MAX_ROM_BYTES = 8 * 1024 * 1024
# RetroPad IDs from libretro.h.
KEYS = {
    Qt.Key_X: 0, Qt.Key_Shift: 2, Qt.Key_Return: 3, Qt.Key_Enter: 3,
    Qt.Key_Up: 4, Qt.Key_Down: 5, Qt.Key_Left: 6, Qt.Key_Right: 7, Qt.Key_Z: 8,
}
# Linux input-event codes for the same RetroPad buttons.
EVDEV_KEYS = {45: 0, 42: 2, 54: 2, 28: 3, 96: 3,
              103: 4, 108: 5, 105: 6, 106: 7, 44: 8}
INPUT_EVENT = Struct("@llHHi")


class GameInfo(C.Structure):
    _fields_ = [("path", C.c_char_p), ("data", C.c_void_p), ("size", C.c_size_t), ("meta", C.c_char_p)]


class Geometry(C.Structure):
    _fields_ = [(name, C.c_uint) for name in ("width", "height", "max_width", "max_height")] + [
        ("aspect", C.c_float)
    ]


class AvInfo(C.Structure):
    _fields_ = [("geometry", Geometry), ("fps", C.c_double), ("sample_rate", C.c_double)]


class AlsaOutput:
    def __init__(self, sample_rate):
        self.device = C.c_void_p()
        self.alsa = C.CDLL("libasound.so.2")
        self.alsa.snd_pcm_open.argtypes = [C.POINTER(C.c_void_p), C.c_char_p, C.c_int, C.c_int]
        self.alsa.snd_pcm_set_params.argtypes = [C.c_void_p, C.c_int, C.c_int, C.c_uint,
                                                  C.c_uint, C.c_int, C.c_uint]
        self.alsa.snd_pcm_writei.argtypes = [C.c_void_p, C.c_void_p, C.c_ulong]
        self.alsa.snd_pcm_writei.restype = C.c_long
        self.alsa.snd_pcm_recover.argtypes = [C.c_void_p, C.c_int, C.c_int]
        self.alsa.snd_pcm_close.argtypes = [C.c_void_p]
        pcm = b"rk_audio" if Path("/run/qt-audio/native").is_socket() else b"plughw:0,0"
        result = self.alsa.snd_pcm_open(C.byref(self.device), pcm, 0, 1)
        if result < 0:
            raise RuntimeError(f"ALSA open failed ({result})")
        # S16_LE, RW_INTERLEAVED, stereo, with software resampling if the codec needs it.
        result = self.alsa.snd_pcm_set_params(self.device, 2, 3, 2, sample_rate, 1, 100000)
        if result < 0:
            self.close()
            raise RuntimeError(f"ALSA setup failed ({result})")

    def write(self, data, frames):
        written = self.alsa.snd_pcm_writei(self.device, data, frames)
        if written < 0 and written != -11:  # EAGAIN just means the buffer is full.
            self.alsa.snd_pcm_recover(self.device, written, 1)
            self.alsa.snd_pcm_writei(self.device, data, frames)

    def close(self):
        if self.device:
            self.alsa.snd_pcm_close(self.device)
            self.device = C.c_void_p()


class Nestopia:
    def __init__(self, video, key_down):
        self.core = C.CDLL(str(APP_DIR / "nestopia_libretro.so"))
        self.video = video
        self.key_down = key_down
        self.audio = None
        self.format = QImage.Format_RGB555
        self.save_dir = bytes(SAVE_DIR)
        self.initialized = False
        self.loaded = False
        self.content = None
        self.save_path = None
        self.bind("retro_set_environment", C.CFUNCTYPE(C.c_bool, C.c_uint, C.c_void_p), self.environment)
        self.bind("retro_set_video_refresh",
                  C.CFUNCTYPE(None, C.c_void_p, C.c_uint, C.c_uint, C.c_size_t), self.frame)
        self.bind("retro_set_audio_sample", C.CFUNCTYPE(None, C.c_int16, C.c_int16), self.sample)
        self.bind("retro_set_audio_sample_batch", C.CFUNCTYPE(C.c_size_t, C.c_void_p, C.c_size_t), self.samples)
        self.bind("retro_set_input_poll", C.CFUNCTYPE(None), lambda: None)
        self.bind("retro_set_input_state",
                  C.CFUNCTYPE(C.c_int16, C.c_uint, C.c_uint, C.c_uint, C.c_uint), self.input_state)
        self.core.retro_load_game.argtypes = [C.POINTER(GameInfo)]
        self.core.retro_load_game.restype = C.c_bool
        self.core.retro_get_system_av_info.argtypes = [C.POINTER(AvInfo)]
        self.core.retro_get_memory_data.argtypes = [C.c_uint]
        self.core.retro_get_memory_data.restype = C.c_void_p
        self.core.retro_get_memory_size.argtypes = [C.c_uint]
        self.core.retro_get_memory_size.restype = C.c_size_t
        self.core.retro_set_controller_port_device.argtypes = [C.c_uint, C.c_uint]

    def bind(self, name, signature, function):
        callback = signature(function)
        setattr(self, name, callback)  # Keep each callback alive while the core can call it.
        setter = getattr(self.core, name)
        setter.argtypes = [signature]
        setter(callback)

    def environment(self, command, value):
        if command == 10:  # RETRO_ENVIRONMENT_SET_PIXEL_FORMAT
            formats = (QImage.Format_RGB555, QImage.Format_RGB32, QImage.Format_RGB16)
            requested = C.cast(value, C.POINTER(C.c_int))[0]
            if 0 <= requested < len(formats):
                self.format = formats[requested]
                return True
        elif command == 3:  # RETRO_ENVIRONMENT_GET_CAN_DUPE
            C.cast(value, C.POINTER(C.c_bool))[0] = True
            return True
        elif command in (9, 31):  # SYSTEM_DIRECTORY, SAVE_DIRECTORY
            C.cast(value, C.POINTER(C.c_char_p))[0] = self.save_dir
            return True
        elif command == 17:  # RETRO_ENVIRONMENT_GET_VARIABLE_UPDATE
            C.cast(value, C.POINTER(C.c_bool))[0] = False
            return True
        return False

    def frame(self, data, width, height, stride):
        if data and width and height:
            pixels = C.string_at(data, height * stride)
            self.video(QImage(pixels, width, height, stride, self.format).copy())

    def sample(self, left, right):
        self.samples((C.c_int16 * 2)(left, right), 1)

    def samples(self, data, frames):
        if self.audio:
            self.audio.write(data, frames)
        return frames

    def input_state(self, port, device, index, button):
        return int(port in (0, 1) and device == 1 and index == 0 and self.key_down(port, button))

    def battery_ram(self):
        return self.core.retro_get_memory_data(0), self.core.retro_get_memory_size(0)

    def start(self, path):
        data = path.read_bytes()
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        self.save_path = SAVE_DIR / (hashlib.sha256(data).hexdigest() + ".sav")
        self.content = C.create_string_buffer(data)
        self.core.retro_init()
        self.initialized = True
        self.core.retro_set_controller_port_device(0, 1)
        self.core.retro_set_controller_port_device(1, 1)
        game = GameInfo(bytes(path), C.cast(self.content, C.c_void_p), len(data), None)
        if not self.core.retro_load_game(C.byref(game)):
            raise RuntimeError("游戏文件无法加载")
        self.loaded = True
        ram, size = self.battery_ram()
        if ram and size and self.save_path.is_file():
            stored = self.save_path.read_bytes()
            if len(stored) == size:
                C.memmove(ram, stored, size)
        av = AvInfo()
        self.core.retro_get_system_av_info(C.byref(av))
        return av.fps, round(av.sample_rate)

    def close(self):
        if self.audio:
            self.audio.close()
            self.audio = None
        if self.loaded:
            try:
                ram, size = self.battery_ram()
                if ram and size:
                    staged = self.save_path.with_suffix(".tmp")
                    staged.write_bytes(C.string_at(ram, size))
                    staged.replace(self.save_path)
            except OSError as exc:
                print(f"FC battery save: {exc}", flush=True)
            finally:
                self.core.retro_unload_game()
                self.loaded = False
        if self.initialized:
            self.core.retro_deinit()
            self.initialized = False


def rom_file(path):
    try:
        if path.is_file() and path.suffix.lower() == ".nes" and 16 < path.stat().st_size <= MAX_ROM_BYTES:
            with path.open("rb") as stream:
                return stream.read(4) == b"NES\x1a"
    except OSError:
        pass
    return False


def usb_volumes():
    devices = [entry for entry in Path("/sys/class/block").iterdir()
               if any(part.startswith("usb") for part in entry.resolve().parts)]
    partitions = [entry for entry in devices if (entry / "partition").is_file()]
    parents = {entry.resolve().parent.name for entry in partitions}
    return partitions + [entry for entry in devices if entry.name not in parents and entry not in partitions]


PAD_KEYS = {304: 8, 305: 0, 307: 8, 308: 0, 314: 2, 315: 3,
            544: 4, 545: 5, 546: 6, 547: 7,
            288: 8, 289: 0, 290: 8, 291: 0, 296: 2, 297: 3}
PAD_AXES = {0: (6, 7), 1: (4, 5), 16: (6, 7), 17: (4, 5)}


def input_bitmap(path):
    return int("".join(word.zfill(16) for word in path.read_text().split()), 16)


class GameInput:
    def __init__(self, fd, port, gamepad):
        self.fd = fd
        self.port = port
        self.mapping = PAD_KEYS if gamepad else EVDEV_KEYS
        self.held = {}
        self.ranges = {}
        if gamepad:
            for axis in PAD_AXES:
                data = bytearray(24)
                try:
                    fcntl.ioctl(fd, 0x80184540 + axis, data)  # EVIOCGABS(axis)
                except OSError:
                    continue
                _, low, high, _, flat, _ = Struct("=6i").unpack(data)
                if high > low:
                    self.ranges[axis] = ((low + high) / 2, max(flat, (high-low)/4))

    def update(self, kind, code, value):
        key = (kind, code)
        if kind == 1 and code in self.mapping and value:
            self.held[key] = self.mapping[code]
        elif kind == 3 and code in self.ranges:
            center, zone = self.ranges[code]
            if abs(value - center) > zone:
                self.held[key] = PAD_AXES[code][int(value > center)]
            else:
                self.held.pop(key, None)
        else:
            self.held.pop(key, None)


class EvdevInputs:
    """Assign independent USB gamepad event devices to the two RetroPad ports."""
    def __init__(self, pads_only=False):
        self.pads_only = pads_only
        self.devices = {}
        self.keys = [set(), set()]
        self.next_scan = 0

    def scan(self, now):
        self.next_scan = now + 0.6
        for event in sorted(Path("/sys/class/input").glob("event*"), key=lambda p: int(p.name[5:])):
            if event.name in self.devices:
                continue
            try:
                bitmap = input_bitmap(event / "device/capabilities/key")
                pad = any(bitmap & (1 << code) for code in (288, 289, 304, 305))
                if not pad and (self.pads_only or any(not bitmap & (1 << key) for key in (28, 44, 57))):
                    continue
                used = {d.port for d in self.devices.values() if d.mapping is PAD_KEYS}
                port = next((i for i in (0, 1) if i not in used), None) if pad else 0
                if port is None:
                    continue
                fd = os.open("/dev/input/" + event.name, os.O_RDONLY | os.O_NONBLOCK)
                self.devices[event.name] = GameInput(fd, port, pad)
            except (OSError, ValueError):
                continue

    def poll(self, now):
        if now >= self.next_scan:
            self.scan(now)
        for keys in self.keys:
            keys.clear()
        for name, device in list(self.devices.items()):
            try:
                events = os.read(device.fd, 64 * INPUT_EVENT.size)
            except BlockingIOError:
                events = None
            except OSError:
                events = b""
            if events == b"":
                os.close(device.fd)
                del self.devices[name]
                continue
            if events:
                for _, _, kind, key, value in INPUT_EVENT.iter_unpack(events):
                    if kind == 1 and key == 1 and value == 1:
                        return True
                    device.update(kind, key, value)
            self.keys[device.port].update(device.held.values())
        return False

    def close(self):
        for device in self.devices.values():
            os.close(device.fd)
        self.devices.clear()
        for keys in self.keys:
            keys.clear()
        self.next_scan = 0


class GameView(QQuickPaintedItem):
    changed = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.keys = set()
        self.remote_key = None
        self.inputs = EvdevInputs()
        self.paths = []
        self.status_text = ""
        self.session = None
        self.image = QImage()
        self.period = 1 / 60
        self.deadline = 0
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.step)
        self.activeFocusChanged.connect(self.keys.clear)
        self.scan()

    @pyqtProperty("QStringList", notify=changed)
    def titles(self):
        return [path.stem for path in self.paths]

    @pyqtProperty(bool, notify=changed)
    def running(self):
        return self.session is not None

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.status_text

    @pyqtSlot()
    def scan(self):
        self.paths = sorted(path for directory in (APP_DIR / "games", ROM_DIR)
                            if directory.is_dir() for path in directory.iterdir() if rom_file(path))
        self.changed.emit()

    @pyqtSlot()
    def import_usb(self):
        added = 0
        mounted = False
        try:
            ROM_DIR.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix="fc-usb-") as mount:
                for device in usb_volumes():
                    result = subprocess.run(["mount", "-t", "vfat", "-o", "ro,nodev,nosuid,noexec",
                                             "/dev/" + device.name, mount], capture_output=True, timeout=3)
                    if result.returncode:
                        continue
                    mounted = True
                    try:
                        for folder in (Path(mount), Path(mount) / "FC"):
                            if folder.is_dir():
                                for path in folder.iterdir():
                                    target = ROM_DIR / path.name
                                    if not target.exists() and rom_file(path):
                                        staged = target.with_suffix(".upload")
                                        shutil.copyfile(path, staged)
                                        staged.replace(target)
                                        added += 1
                    finally:
                        subprocess.run(["umount", mount], check=True, capture_output=True, timeout=3)
            self.status_text = f"已导入 {added} 个游戏" if added else (
                "没有新的 .nes 文件。请放在 U 盘根目录或 FC 文件夹。" if mounted else
                "未检测到可读取的 FAT32 U 盘。"
            )
        except (OSError, subprocess.SubprocessError) as exc:
            self.status_text = f"导入中断，已导入 {added} 个游戏。"
            print(f"FC USB import: {exc}", flush=True)
        self.scan()

    @pyqtSlot(int)
    def play(self, index):
        if not 0 <= index < len(self.paths):
            return
        self.stop()
        try:
            self.session = Nestopia(self.show_frame, self.key_down)
            fps, rate = self.session.start(self.paths[index])
            self.period = 1 / fps if 40 <= fps <= 70 else 1 / 60
            self.status_text = self.paths[index].stem
            try:
                self.session.audio = AlsaOutput(rate)
            except (OSError, RuntimeError) as exc:
                self.status_text += " · 音频不可用"
                print(f"FC audio: {exc}", flush=True)
        except (OSError, RuntimeError) as exc:
            self.stop()
            self.status_text = str(exc)
            self.changed.emit()
            return
        self.deadline = time.monotonic()
        self.changed.emit()
        self.forceActiveFocus()
        self.step()

    def step(self):
        if self.session:
            if self.inputs.poll(time.monotonic()):
                self.stop()
                return
            self.session.core.retro_run()
            now = time.monotonic()
            self.deadline = max(self.deadline + self.period, now)
            self.timer.start(max(1, round(1000 * (self.deadline - now))))

    def key_down(self, port, button):
        return (port == 0 and (button in self.keys or button == self.remote_key)) or button in self.inputs.keys[port]

    @pyqtSlot(str)
    def remote_button(self, key):
        self.remote_key = {"开始": 3, "↑": 4, "↓": 5, "←": 6, "→": 7, "OK": 8}.get(key)

    @pyqtSlot()
    def stop(self):
        self.timer.stop()
        self.keys.clear()
        self.remote_key = None
        self.inputs.close()
        if self.session:
            self.session.close()
            self.session = None
            self.image = QImage()
            self.update()
            self.changed.emit()

    def show_frame(self, frame):
        self.image = frame
        self.update()

    def paint(self, painter):
        if not self.image.isNull():
            # Keep the classic 4:3 display shape on both 1024x600 and HDMI.
            width = min(self.width(), self.height() * 4 / 3)
            height = width * 3 / 4
            painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
            painter.drawImage(QRectF((self.width() - width) / 2,
                                     (self.height() - height) / 2, width, height), self.image)

    def keyPressEvent(self, event):
        key = event.key()
        if self.running and key == Qt.Key_Escape:
            self.stop()
        elif self.running and key in KEYS:
            self.keys.add(KEYS[key])
        else:
            super().keyPressEvent(event)
            return
        event.accept()

    def keyReleaseEvent(self, event):
        if event.key() in KEYS:
            if not event.isAutoRepeat():
                self.keys.discard(KEYS[event.key()])
            event.accept()
        else:
            super().keyReleaseEvent(event)
