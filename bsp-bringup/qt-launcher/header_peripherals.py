"""UART and GPIO interfaces for modules connected to the 40-pin header."""

from contextlib import closing
import colorsys
import math
import fcntl
import os
from pathlib import Path
from select import select
import sqlite3
import struct
import termios as tty
from threading import Event, Thread
import time

from PyQt5.QtCore import QObject, QSettings, Qt, QSocketNotifier, QTimer, pyqtProperty, pyqtSignal, pyqtSlot


def open_uart(path, baud, *, lock=False):
    fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        if lock:
            # A probe and a print job must not change tty settings or flush each other.
            deadline = time.monotonic() + 1.5
            while True:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(.025)
        attrs = tty.tcgetattr(fd)
        attrs[:4] = [0, 0, tty.CLOCAL | tty.CREAD | tty.CS8, 0]
        attrs[4:6] = [baud, baud]
        attrs[6][tty.VMIN] = attrs[6][tty.VTIME] = 0
        tty.tcsetattr(fd, tty.TCSANOW, attrs)
        tty.tcflush(fd, tty.TCIOFLUSH)
    except BaseException:
        os.close(fd)
        raise
    return fd


def coordinate(value, hemisphere, maximum):
    digits = 2 if maximum == 90 else 3
    degrees = int(value[:digits])
    minutes = float(value[digits:])
    result = degrees + minutes / 60
    valid = "NS" if maximum == 90 else "EW"
    if hemisphere not in tuple(valid) or not (0 <= minutes < 60 and 0 <= result <= maximum):
        raise ValueError("Invalid NMEA position")
    return round(-result if hemisphere in ("S", "W") else result, 6)


def nmea_update(raw):
    """Decode status and navigation values from checksum-validated NMEA sentences."""
    if not raw.startswith(b"$") or b"*" not in raw:
        return None
    payload, checksum = raw[1:].rsplit(b"*", 1)
    xor = 0
    for value in payload:
        xor ^= value
    if len(checksum) != 2 or xor != int(checksum, 16):
        return None
    fields = payload.decode("ascii").split(",")
    if len(fields[0]) != 5:
        return None
    sentence = fields[0][-3:]
    updates = {}
    if sentence == "GGA":
        updates = dict(fix=int(fields[6] or 0) > 0, satellites=int(fields[7] or 0))
        if updates["fix"]:
            updates.update(latitude=coordinate(fields[2], fields[3], 90),
                           longitude=coordinate(fields[4], fields[5], 180),
                           altitude=float(fields[9]) if fields[9] else None)
    elif sentence == "RMC":
        updates = dict(fix=fields[2] == "A")
        if updates["fix"]:
            updates.update(latitude=coordinate(fields[3], fields[4], 90),
                           longitude=coordinate(fields[5], fields[6], 180),
                           speed=round(float(fields[7] or 0) * 1.852, 1))
    if sentence in ("GGA", "RMC") and len(fields[1]) >= 6:
        updates["utc"] = ":".join(fields[1][start:start + 2] for start in (0, 2, 4))
    return updates


class GnssReceiver(QObject):
    changed = pyqtSignal()
    PORT = "/dev/ttyS8"
    RATES = (115200, 9600, 38400, 4800, 19200, 57600)

    def __init__(self):
        super().__init__()
        self.fd = None
        self.buffer = b""
        self.values = {}
        self.last_update = 0
        self.last_fix_record = 0
        self.rate_index = 0
        self.opened = 0
        self.message = ""
        self.timer = QTimer(self, interval=200)
        self.timer.timeout.connect(self.poll)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(self.values, message=self.message)

    @pyqtSlot(bool)
    def set_active(self, active):
        if active:
            self.values = {}
            self.last_update = 0
            self.last_fix_record = 0
            self.buffer = b""
            self.timer.start()
            self.poll()
        else:
            self.close()

    def close(self):
        self.timer.stop()
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def poll(self):
        try:
            if self.fd is None:
                self.fd = open_uart(self.PORT, getattr(tty, f"B{self.RATES[self.rate_index]}"))
                self.opened = time.monotonic()
            try:
                incoming = os.read(self.fd, 4096)
            except BlockingIOError:
                incoming = b""
        except OSError:
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None
            self.values = {}
            self.message = "UART8 不可用"
            self.changed.emit()
            return
        lines = (self.buffer + incoming).split(b"\n")
        self.buffer = lines.pop()[-1024:]
        for raw in lines:
            try:
                update = nmea_update(raw.strip())
            except (IndexError, ValueError):
                continue
            if update is None:
                continue
            self.last_update = time.monotonic()
            if "fix" in update:
                self.last_fix_record = self.last_update
                if not update["fix"]:
                    self.clear_position()
            self.values.update(update)
        if time.monotonic() - self.last_update > 4:
            self.values = {}
            self.message = f"等待 NMEA · {self.RATES[self.rate_index]} 波特"
            if time.monotonic() - max(self.opened, self.last_update) >= 4:
                os.close(self.fd)
                self.fd = None
                self.buffer = b""
                self.rate_index = (self.rate_index + 1) % len(self.RATES)
        else:
            if time.monotonic() - self.last_fix_record > 4:
                self.clear_position()
            self.message = "已定位" if self.values.get("fix") else "正在搜星，尚未定位"
        self.changed.emit()

    def clear_position(self):
        for field in ("fix", "latitude", "longitude", "altitude", "speed"):
            self.values.pop(field, None)


class FingerprintProtocol:
    PREFIX = b"\xef\x01\xff\xff\xff\xff"

    def __init__(self, fd, cancel):
        self.fd = fd
        self.cancel = cancel

    def command(self, instruction, args=b""):
        if self.cancel.is_set():
            raise InterruptedError()
        content = bytes([instruction]) + args
        body = struct.pack("!BH", 1, len(content) + 2) + content
        packet = self.PREFIX + body + struct.pack("!H", sum(body))
        if os.write(self.fd, packet) != len(packet):
            raise OSError("UART packet not fully sent")
        response = bytearray()
        deadline = time.monotonic() + 1.5
        while not self.cancel.is_set() and time.monotonic() < deadline:
            ready, _, _ = select([self.fd], [], [], 0.1)
            if ready:
                response.extend(os.read(self.fd, 512))
            offset = response.find(self.PREFIX)
            if offset < 0:
                del response[:-5]
                continue
            del response[:offset]
            if len(response) < 9:
                continue
            length = int.from_bytes(response[7:9], "big")
            if response[6] != 7 or not 3 <= length <= 258:
                raise ValueError("无效的 AS608 应答包")
            if len(response) >= 9 + length:
                payload = response[9:7 + length]
                if sum(response[6:7 + length]) & 0xffff != int.from_bytes(response[7 + length:9 + length], "big"):
                    raise ValueError("AS608 应答校验失败")
                return bytes(payload)
        if self.cancel.is_set():
            raise InterruptedError()
        raise TimeoutError("模块未应答，检查 3.3 V、共地和 TX/RX")

    def require(self, code, args=b""):
        payload = self.command(code, args)
        if payload[0]:
            raise ValueError(f"模块返回 0x{payload[0]:02X}")
        return payload[1:]

    def wait_finger(self, placed):
        deadline = time.monotonic() + 18
        while time.monotonic() < deadline:
            result = self.command(0x01)[0]
            if result == (0 if placed else 2):
                return
            if result not in (0, 2):
                raise ValueError(f"采集失败 0x{result:02X}，请擦拭窗口后重试")
            if self.cancel.wait(0.16):
                raise InterruptedError()
        raise TimeoutError("等待手指超时")

    def free_slot(self, capacity):
        for page in range((capacity + 255) // 256):
            bits = self.require(0x1F, bytes([page]))
            if len(bits) < 32:
                raise ValueError("模块未返回模板索引")
            for slot in range(page * 256, min(capacity, (page + 1) * 256)):
                if not bits[(slot % 256) // 8] & (1 << (slot % 8)):
                    return slot
        raise ValueError("模板库已满")


class FingerprintSensor(QObject):
    matched = pyqtSignal(int)
    changed = pyqtSignal()
    status_text = pyqtSignal(str)
    finished = pyqtSignal(str, int, int)
    PORT = "/dev/ttyS3"

    def __init__(self):
        super().__init__()
        self.status = "接好模块后点击检测"
        self.count = self.capacity = -1
        self.busy = False
        self.cancel = Event()
        self.status_text.connect(self.set_status)
        self.finished.connect(self.report)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(message=self.status, count=self.count, capacity=self.capacity, busy=self.busy)

    def set_status(self, text):
        self.status = text
        self.changed.emit()

    def report(self, text, count, capacity):
        self.busy = False
        self.count, self.capacity = count, capacity
        self.set_status(text)

    @pyqtSlot(str)
    def run(self, operation):
        if operation not in ("probe", "enroll", "match") or self.busy:
            return
        self.busy = True
        self.cancel.clear()
        self.set_status("正在检测 AS608…")
        Thread(target=self.worker, args=(operation,), daemon=True).start()

    @pyqtSlot()
    def stop(self):
        self.cancel.set()

    def worker(self, operation):
        fd = None
        capacity = count = -1
        try:
            fd = open_uart(self.PORT, tty.B57600)
            sensor = FingerprintProtocol(fd, self.cancel)
            parameters = sensor.require(0x0F)
            capacity = struct.unpack_from("!H", parameters, 4)[0]
            if not 1 <= capacity <= 1024:
                raise ValueError("模板容量超出预期")
            count = struct.unpack("!H", sensor.require(0x1D))[0]
            message = "AS608 通信正常"
            if operation == "enroll":
                slot = sensor.free_slot(capacity)
                self.status_text.emit("请将手指放在采集窗口")
                sensor.wait_finger(True)
                sensor.require(0x02, b"\x01")
                self.status_text.emit("先抬起手指")
                sensor.wait_finger(False)
                self.status_text.emit("再次放上同一手指")
                sensor.wait_finger(True)
                sensor.require(0x02, b"\x02")
                sensor.require(0x05)
                sensor.require(0x06, struct.pack("!BH", 1, slot))
                count += 1
                message = f"录入成功，模板 ID {slot}"
            elif operation == "match":
                self.status_text.emit("请放上要识别的手指")
                sensor.wait_finger(True)
                sensor.require(0x02, b"\x01")
                result = sensor.command(0x04, struct.pack("!BHH", 1, 0, capacity))
                if result[0] == 0:
                    slot, score = struct.unpack("!HH", result[1:])
                    message = f"匹配到模板 ID {slot}，匹配分值 {score}"
                    self.matched.emit(slot)
                elif result[0] == 9:
                    message = "未匹配到已录入的指纹"
                else:
                    message = f"搜索失败，模块返回 0x{result[0]:02X}"
        except InterruptedError:
            message = "操作已取消"
        except TimeoutError as error:
            message = str(error)
        except (OSError, struct.error) as error:
            message = f"无法读取 AS608（{error}）"
        except ValueError as error:
            message = str(error)
        finally:
            if fd is not None:
                os.close(fd)
        self.finished.emit(message, count, capacity)


class HallSensor(QObject):
    changed = pyqtSignal()
    CHIP_INFO = 0x8044B401
    LINE_EVENT = 0xC030B404
    LINE_VALUE = 0xC040B408
    EVENT = struct.Struct("=QI4x")
    # The former minimum period was 500 µs. Qualify both halves of a pulse.
    MIN_LEVEL_NS = 250_000

    def __init__(self):
        super().__init__()
        self.fd = None
        self.notifier = None
        self.level = -1
        self.edge_at = 0
        self.pending_fall = None
        self.count = 0
        self.period = 0
        self.last = 0
        self.pulses = 1
        self.message = ""
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.changed.emit)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        running = self.period and time.monotonic_ns() - self.last < max(2_500_000_000, self.period * 2)
        return dict(level=self.level, count=self.count, pulses=self.pulses, message=self.message,
                    hz=round(1e9 / self.period, 2) if running else 0,
                    rpm=round(60e9 / (self.period * self.pulses), 1) if running else 0)

    @pyqtSlot(bool)
    def set_active(self, active):
        if not active:
            self.close()
            self.changed.emit()
            return
        if self.fd is not None:
            return
        self.last = self.period = 0
        try:
            for dev in sorted(Path("/dev").glob("gpiochip*")):
                with dev.open("rb", buffering=0) as chip:
                    info = bytearray(68)
                    fcntl.ioctl(chip, self.CHIP_INFO, info)
                    if b"gpio3" not in (bytes(info[:32]).rstrip(b"\0"), bytes(info[32:64]).rstrip(b"\0")):
                        continue
                    # J14 pin 7 is gpio3 line 8. The board pinctrl also sets its pull-up.
                    request = bytearray(struct.pack("=III32si", 8, 1 | (1 << 5), 3, b"rk3568-hall", -1))
                    fcntl.ioctl(chip, self.LINE_EVENT, request)
                    self.fd = struct.unpack_from("=i", request, 44)[0]
                    break
            if self.fd is None:
                raise OSError("找不到 GPIO3")
            self.sample_baseline()
            self.notifier = QSocketNotifier(self.fd, QSocketNotifier.Read, self)
            self.notifier.activated.connect(self.read_events)
            self.timer.start()
        except OSError as error:
            self.close()
            self.message = f"GPIO 未就绪（{error}）"
        self.changed.emit()

    def sample_baseline(self):
        data = bytearray(64)
        self.edge_at = time.monotonic_ns()
        fcntl.ioctl(self.fd, self.LINE_VALUE, data)
        self.level = data[0]
        self.pending_fall = None
        self.message = "等待磁铁经过" if self.level else "D0 已拉低，等待释放"

    def read_events(self, fd):
        if fd != self.fd:
            return
        try:
            data = os.read(fd, self.EVENT.size * 16)
        except OSError as error:
            self.close()
            self.message = f"GPIO 读取失败（{error}）"
            self.changed.emit()
            return
        for stamp, edge in self.EVENT.iter_unpack(data):
            if stamp <= self.edge_at:
                continue
            width = stamp - self.edge_at
            if edge == 2:
                self.pending_fall = stamp if self.level == 1 and width >= self.MIN_LEVEL_NS else None
                self.message = "D0 已拉低，等待释放"
            elif edge == 1:
                if self.pending_fall is not None and width >= self.MIN_LEVEL_NS:
                    self.period = self.pending_fall - self.last if self.last else 0
                    self.last = self.pending_fall
                    self.count += 1
                    self.message = "已记录完整脉冲"
                elif self.level == 0:
                    self.message = "等待磁铁经过"
                self.pending_fall = None
            else:
                continue
            self.level = 1 if edge == 1 else 0
            self.edge_at = stamp
        # The 250 ms display timer publishes state even during bursts of IRQs.

    @pyqtSlot()
    def reset(self):
        self.count = self.last = self.period = 0
        if self.fd is not None:
            try:
                self.sample_baseline()
            except OSError as error:
                self.close()
                self.message = f"GPIO 读取失败（{error}）"
        self.changed.emit()

    @pyqtSlot(int)
    def set_pulses(self, pulses):
        self.pulses = min(32, max(1, pulses))
        self.changed.emit()

    def close(self):
        self.timer.stop()
        if self.notifier:
            self.notifier.setEnabled(False)
            self.notifier.deleteLater()
            self.notifier = None
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        self.level = -1
        self.pending_fall = None
        self.last = self.period = 0


class UltrasonicSensor(QObject):
    changed = pyqtSignal()
    measured = pyqtSignal(object, str)
    DEVICE = Path("/sys/bus/platform/devices/ultrasonic-sensor")

    def __init__(self):
        super().__init__()
        self.distance = None
        self.recent = (0, None)
        self.message = ""
        self.pending = False
        self.active = False
        self.timer = QTimer(self, interval=400)
        self.timer.timeout.connect(self.poll)
        self.measured.connect(self.report)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(distance=self.distance, message=self.message)

    @pyqtSlot(bool)
    def set_active(self, active):
        self.active = active
        if active:
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()
            self.distance = None

    def poll(self):
        if not self.pending:
            self.pending = True
            Thread(target=self.read_iio, daemon=True).start()

    def read_iio(self):
        device = next(self.DEVICE.glob("iio:device*"), None)
        if device is None:
            self.measured.emit(None, "超声波 IIO 驱动未就绪")
            return
        try:
            raw = int((device / "in_distance_raw").read_text())
            scale = float((device / "in_distance_scale").read_text())
            distance = raw * scale * 100
        except (OSError, ValueError):
            self.measured.emit(None, "测距超时，未收到有效回波")
        else:
            if 2 <= distance <= 400:
                self.measured.emit(round(distance, 1), "测距正常")
            else:
                self.measured.emit(None, "回波超出 2–400 cm 范围")

    def report(self, distance, message):
        self.recent = (time.monotonic(), distance)
        self.pending = False
        if self.active:
            self.distance = distance
            self.message = message
            self.changed.emit()


class Pn532Protocol:
    PREFIX = b"\x00\x00\xff"
    ACK = b"\x00\x00\xff\x00\xff\x00"

    @classmethod
    def packet(cls, instruction, parameters=b""):
        data = bytes([0xD4, instruction]) + parameters
        return cls.PREFIX + bytes([len(data), -len(data) & 0xff]) + data + bytes([-sum(data) & 0xff, 0])

    def __init__(self, fd, cancel):
        self.fd = fd
        self.cancel = cancel
        # HSU 字节流属于串口会话，半帧必须保留到下一次收包。
        self.received = bytearray()

    def command(self, instruction, parameters=b"", wake=False):
        try:
            return self.exchange(instruction, parameters, wake)
        except TimeoutError:
            if instruction not in (0x14, 0x02, 0x32, 0x4A):
                raise
            return self.exchange(instruction, parameters, wake)

    def exchange(self, instruction, parameters, wake):
        if self.cancel.is_set():
            raise InterruptedError()
        packet = self.packet(instruction, parameters)
        if wake:
            packet = b"\x55\x55" + bytes(14) + packet
        if os.write(self.fd, packet) != len(packet):
            raise OSError("UART packet not fully sent")
        sample = self.received
        deadline = time.monotonic() + (0.45 if instruction == 0x4A else 1.2)
        issue = ""
        while not self.cancel.is_set() and time.monotonic() < deadline:
            ready, _, _ = select([self.fd], [], [], 0.1)
            if ready:
                sample.extend(os.read(self.fd, 512))
            while len(sample) >= 6:
                start = sample.find(self.PREFIX)
                if start < 0:
                    del sample[:-2]
                    break
                del sample[:start]
                if len(sample) < 6:
                    break
                if sample.startswith(self.ACK):
                    del sample[:6]
                    continue
                length, check = sample[3:5]
                if length == 255 or (length + check) & 0xff:
                    issue = "帧头或长度校验异常"
                    del sample[0]
                    continue
                end = length + 7
                if len(sample) < end:
                    break
                body = sample[5:5 + length]
                checksum, tail = sample[5 + length:7 + length]
                if (sum(body) + checksum) & 0xff or tail != 0:
                    issue = "数据校验或帧尾异常"
                    del sample[0]
                    continue
                del sample[:end]
                if body == b"\x7f":
                    raise ValueError(f"PN532 拒绝命令 {instruction:02X}")
                if body[:2] != bytes([0xD5, instruction + 1]):
                    # 忽略本机发出的命令回显及上一条命令迟到的应答。
                    issue = ("收到发出命令的回显，请检查 TX/RX" if body[:1] == b"\xd4"
                             else f"应答类型不匹配（{body[:2].hex()}）")
                    continue
                # HSU 在应答结束后显式确认，给模块留出切回接收态的时间。
                os.write(self.fd, self.ACK)
                tty.tcdrain(self.fd)
                self.cancel.wait(0.025)
                return bytes(body[2:])
        if self.cancel.is_set():
            raise InterruptedError()
        raise TimeoutError(f"命令 {instruction:02X}：{issue or 'PN532 未应答，检查供电、共地和 TX/RX'}")


class NfcReader(QObject):
    changed = pyqtSignal()
    card_seen = pyqtSignal(str)
    reader_status = pyqtSignal(str, str)
    notification = pyqtSignal(str)
    DATABASE = Path("/var/lib/rk3568-nfc/attendance.sqlite3")
    PORT = "/dev/ttyS7"

    def __init__(self):
        super().__init__()
        self.message = "正在连接 PN532…"
        self.firmware = ""
        self.uid = ""
        self.cancel = Event()
        self.pending = []
        self.history = []
        self.card_seen.connect(self.check_in)
        self.reader_status.connect(self.update_status)

    def start(self):
        self.load_history()
        Thread(target=self.monitor, daemon=True).start()

    def update_status(self, firmware, message):
        self.firmware = firmware
        self.message = message
        self.changed.emit()

    def connect_store(self):
        self.DATABASE.parent.mkdir(parents=True, exist_ok=True)
        return sqlite3.connect(self.DATABASE, timeout=1)

    @pyqtSlot()
    def load_history(self):
        try:
            with closing(self.connect_store()) as db, db:
                db.execute("CREATE TABLE IF NOT EXISTS cards (uid TEXT PRIMARY KEY, name TEXT NOT NULL)")
                db.execute("CREATE TABLE IF NOT EXISTS visits (uid TEXT NOT NULL, day TEXT NOT NULL, "
                           "at TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(uid, day))")
                self.history = [dict(at=at, name=name) for at, name in db.execute(
                    "SELECT at, name FROM visits ORDER BY at DESC, rowid DESC LIMIT 50")]
        except (sqlite3.Error, OSError) as error:
            self.message = f"签到记录无法读取：{error}"
        self.changed.emit()

    def save_visit(self, uid, new_name=""):
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        with closing(self.connect_store()) as db, db:
            if new_name:
                db.execute("INSERT INTO cards(uid, name) VALUES (?, ?)", (uid, new_name))
            row = db.execute("SELECT name FROM cards WHERE uid=?", (uid,)).fetchone()
            if not row:
                return False
            name = row[0]
            inserted = db.execute("INSERT INTO visits(uid, day, at, name) VALUES (?, ?, ?, ?) "
                                  "ON CONFLICT(uid, day) DO NOTHING", (uid, now[:10], now, name)).rowcount
        self.message = f"{name} · {now[11:]} 签到成功" if inserted else f"{name} · {now[11:]} 已读卡，今天已签到"
        self.load_history()
        return True

    @pyqtSlot(str)
    def check_in(self, uid):
        self.uid = uid
        try:
            if not self.save_visit(uid):
                if uid not in self.pending:
                    self.pending.append(uid)
                self.message = f"发现新卡 {uid}，待登记"
        except (sqlite3.Error, OSError) as error:
            self.message = f"签到保存失败：{error}"
        self.changed.emit()
        self.notification.emit(self.message)

    @pyqtSlot(str)
    def enroll(self, name):
        name = name.strip()
        if not self.pending or not 1 <= len(name) <= 32:
            return
        try:
            self.save_visit(self.pending[0], name)
            self.pending.pop(0)
        except (sqlite3.Error, OSError) as error:
            self.message = f"登记失败：{error}"
        self.changed.emit()
        self.notification.emit(self.message)

    @pyqtSlot()
    def skip(self):
        if self.pending:
            self.pending.pop(0)
            self.changed.emit()

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(message=self.message, firmware=self.firmware, uid=self.uid,
                    pending=self.pending[0] if self.pending else "", history=self.history)

    def monitor(self):
        while not self.cancel.is_set():
            try:
                self.scan_cards()
            except InterruptedError:
                return
            except (ValueError, OSError) as error:
                self.reader_status.emit("", f"读卡器连接失败，正在重试：{error}")
                self.cancel.wait(3)

    def scan_cards(self):
        fd = open_uart(self.PORT, tty.B115200)
        try:
            # UART7 使用中断收包。短 ACK 只有六字节，单字节触发也能及时送达帧尾。
            trigger = Path("/sys/class/tty") / Path(self.PORT).name / "rx_trig_bytes"
            if trigger.exists() and trigger.read_text().strip() != "1":
                trigger.write_text("1\n")
            bus = Pn532Protocol(fd, self.cancel)
            # 重连时先结束可能遗留的寻卡命令，再从新的应答边界开始。
            os.write(fd, bus.ACK)
            tty.tcdrain(fd)
            self.cancel.wait(0.05)
            tty.tcflush(fd, tty.TCIFLUSH)
            bus.command(0x14, b"\x01\x14\x00", wake=True)
            info = bus.command(0x02)
            if len(info) != 4 or info[0] != 0x32:
                raise ValueError("固件应答不是 PN532")
            bus.command(0x32, b"\x05\xff\x01\x02")
            self.reader_status.emit(f"{info[1]}.{info[2]}", "自动监听中，请刷卡")
            last_uid = ""
            misses = 0
            while not self.cancel.is_set():
                # 寻卡应答可能延后一包。重试同一个只读寻卡命令，避免固件查询抢走 UID。
                target = bus.command(0x4A, b"\x01\x00")
                if target == b"\x00":
                    misses += 1
                    if misses >= 2:
                        last_uid = ""
                elif (len(target) >= 6 and target[0] == 1 and target[5] in (4, 7, 10)
                      and len(target) >= 6 + target[5]):
                    misses = 0
                    uid = target[6:6 + target[5]].hex(":").upper()
                    if uid != last_uid:
                        self.card_seen.emit(uid)
                        last_uid = uid
                else:
                    raise ValueError("PN532 返回无效 UID")
                self.cancel.wait(0.12)
        finally:
            os.close(fd)


PIXELS = 10
SPI_HZ = 3_200_000
RESET = bytes(160)  # 标称 400 µs 的低电平，用于帧边界。
SPI_BYTE = tuple(int("".join("1100" if value & (1 << bit) else "1000"
                             for bit in range(7, -1, -1)), 2).to_bytes(4, "big")
                 for value in range(256))


def strip_packet(pixels, brightness, order="GRB"):
    channels = tuple("RGB".index(channel) for channel in order)
    frame = bytearray(RESET)
    for pixel in pixels:
        for channel in channels:
            frame.extend(SPI_BYTE[(pixel[channel] * brightness + 50) // 100])
    frame.extend(RESET)
    return bytes(frame)


def spi_rgb_frame(red, green, blue, brightness, order="GRB"):
    return strip_packet([(red, green, blue)] * PIXELS, brightness, order)


def effect_pixel(effect, index, seconds):
    if effect == "彩虹流动":
        rgb = colorsys.hsv_to_rgb((index / PIXELS - seconds / 5) % 1, 1, 1)
        return tuple(round(255 * c) for c in rgb)
    if effect == "蓝色呼吸":
        level = (1 - math.cos(seconds * math.tau / 3)) / 2
        return (0, round(70 * level), round(255 * level))
    if effect == "流星拖尾":
        level = max(0, 1 - (seconds * PIXELS / 2.5 - index) % PIXELS / 4) ** 2
        return (round(255 * level), round(130 * level), round(35 * level))
    if effect == "往返扫描":
        center = (PIXELS - 1) * (1 - math.cos(seconds * math.tau / 4)) / 2
        level = max(0, 1 - abs(center - index) / 2.5)
        return (round(255 * level), 0, round(95 * level))
    if effect == "剧院追逐":
        return (0, 220, 90) if (index - int(seconds * 4)) % 3 == 0 else (0, 0, 0)
    if effect == "星光闪烁":
        level = max(0, math.sin(index * 7.3 + seconds * (0.9 + index % 5 / 5))) ** 4
        return (round(190 * level), round(220 * level), round(255 * level))
    raise ValueError(effect)


class RgbStrip(QObject):
    changed = pyqtSignal()
    DEVICE = "/dev/spidev3.0"
    SET_SPEED = 0x40046B04

    EFFECTS = ("彩虹流动", "蓝色呼吸", "流星拖尾", "往返扫描", "剧院追逐", "星光闪烁")

    def __init__(self):
        super().__init__()
        self.color = (0, 0, 0)
        self.brightness = 12
        self.effect = ""
        self.started = 0
        self.settings = QSettings("rk3568", "rgb-strip")
        self.tail_test = False
        self.order = self.settings.value("colorOrder", "GRB")
        if not isinstance(self.order, str) or sorted(self.order) != list("BGR"):
            self.order = "GRB"
        self.calibration = ""
        self.timer = QTimer(self, interval=33)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.update)
        self.message = "先接 5 V 独立电源，再选择颜色"

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(brightness=self.brightness, message=self.message, effect=self.effect,
                    order=self.order, color=list(self.color), calibration=self.calibration)

    @pyqtProperty("QStringList", constant=True)
    def effects(self):
        return list(self.EFFECTS)

    @pyqtSlot()
    def test_tail(self):
        self.set_color(0, 0, 0)
        self.tail_test = True
        self.update()

    @pyqtSlot()
    def start_calibration(self):
        self.tail_test = False
        self.timer.stop()
        self.effect = ""
        self.calibration = "first"
        self.update()
        self.changed.emit()

    @pyqtSlot(str)
    def observed_color(self, channel):
        if channel not in ("R", "G", "B") or not self.calibration:
            return
        if self.calibration == "first":
            self.calibration = channel
        elif self.calibration != channel:
            self.order = self.calibration + channel + next(
                c for c in "RGB" if c not in (self.calibration, channel))
            self.settings.setValue("colorOrder", self.order)
            self.settings.sync()
            self.calibration = ""
            self.color = (255, 0, 0)
        self.update()
        self.changed.emit()

    @pyqtSlot(str)
    def set_effect(self, name):
        if name in self.EFFECTS:
            self.tail_test = False
            self.calibration = ""
            self.effect = name
            self.started = time.monotonic()
            self.timer.start()
            self.update()
            self.changed.emit()

    @pyqtSlot(int, int, int)
    def set_color(self, red, green, blue):
        self.tail_test = False
        self.timer.stop()
        self.effect = ""
        self.calibration = ""
        self.color = tuple(min(255, max(0, value)) for value in (red, green, blue))
        self.update()

    @pyqtSlot(int)
    def set_brightness(self, brightness):
        self.brightness = min(50, max(1, brightness))
        self.update()
        self.changed.emit()

    def update(self):
        try:
            with open(self.DEVICE, "wb", buffering=0) as spi:
                fcntl.ioctl(spi, self.SET_SPEED, struct.pack("=I", SPI_HZ))
                if self.calibration:
                    sample = (255, 0, 0) if self.calibration == "first" else (0, 255, 0)
                    packet = spi_rgb_frame(*sample, 12, "RGB")
                elif self.tail_test:
                    pixels = [(0, 0, 0)] * (PIXELS - 1) + [(255, 0, 0)]
                    packet = strip_packet(pixels, self.brightness, self.order)
                elif self.effect:
                    elapsed = time.monotonic() - self.started
                    pixels = (effect_pixel(self.effect, i, elapsed) for i in range(PIXELS))
                    packet = strip_packet(pixels, self.brightness, self.order)
                else:
                    packet = spi_rgb_frame(*self.color, self.brightness, self.order)
                if spi.write(packet) != len(packet):
                    raise OSError("SPI 数据发送不完整")
        except OSError as error:
            self.timer.stop()
            self.effect = ""
            self.calibration = ""
            message = f"发送失败（{error}）"
        else:
            message = ("当前灯效：" + self.effect if self.effect else
                       ("已发送灯带数据" if any(self.color) else "已发送关灯指令"))
        if self.tail_test and not message.startswith("发送失败"):
            message = "末珠测试：只有从 DIN 数第 10 颗应亮红灯"
        if self.calibration:
            step = 1 if self.calibration == "first" else 2
            message = f"校色 {step}/2：请选择灯珠现在实际亮起的颜色"
        if message != self.message:
            self.message = message
            self.changed.emit()
