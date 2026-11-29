"""MPU-6050 on I²C5 and USB printing for the Qt peripheral pages."""

import ctypes as ct
import errno
import fcntl
import os
from pathlib import Path
from select import select
import struct
import termios
from threading import Thread
import time

from PyQt5.QtCore import QObject, QRect, Qt, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from PyQt5.QtGui import QColor, QFont, QFontDatabase, QFontMetrics, QImage, QPainter

from board_info import BoardInfo
from header_peripherals import open_uart


class I2cMessage(ct.Structure):
    _fields_ = [
        ("address", ct.c_uint16), ("flags", ct.c_uint16),
        ("length", ct.c_uint16), ("buffer", ct.c_void_p),
    ]


class I2cTransfer(ct.Structure):
    _fields_ = [("messages", ct.POINTER(I2cMessage)), ("count", ct.c_uint32)]


class Mpu6050:
    BUS = "/dev/i2c-5"
    ADDRESSES = (0x68, 0x69)
    I2C_SLAVE = 0x0703
    I2C_RDWR = 0x0707

    def __init__(self):
        self.address = None
        self.model = None

    @classmethod
    def read(cls, fd, address, reg, count):
        register = ct.create_string_buffer(bytes([reg]))
        result = ct.create_string_buffer(count)
        messages = (I2cMessage * 2)(
            (address, 0, 1, ct.addressof(register)),
            (address, 1, count, ct.addressof(result)),
        )
        if fcntl.ioctl(fd, cls.I2C_RDWR, I2cTransfer(messages, 2)) != 2:
            raise OSError(errno.EIO, "Short I²C transfer")
        return result.raw

    def initialize(self, fd):
        probes = []
        for address in self.ADDRESSES:
            try:
                fcntl.ioctl(fd, self.I2C_SLAVE, address)
                identity = self.read(fd, address, 0x75, 1)
            except OSError as error:
                if error.errno not in (errno.ENXIO, errno.EREMOTEIO, errno.EBUSY):
                    raise
                status = "地址被占用" if error.errno == errno.EBUSY else "无应答"
                probes.append(f"0x{address:02X} {status}")
                continue
            if identity in (b"\x68", b"\x70"):
                is_6500 = identity == b"\x70"
                # PLL on X gyro, DLPF enabled, 100 Hz samples, ±250 °/s and ±2 g.
                settings = [(0x6B, 1), (0x6C, 0), (0x1A, 3), (0x19, 9), (0x1B, 0), (0x1C, 0)]
                if is_6500:
                    settings.append((0x1D, 3))  # MPU-6500 加速度计有独立低通滤波寄存器。
                for register, value in settings:
                    if os.write(fd, bytes([register, value])) != 2:
                        raise OSError(errno.EIO, "Short MPU-6050 configuration write")
                time.sleep(0.08)
                self.model = "MPU-6500" if is_6500 else "MPU-6050"
                return address
            probes.append(f"0x{address:02X} 芯片 ID 0x{identity[0]:02X}（支持 0x68 / 0x70）")
        raise OSError(errno.ENODEV, "I²C5：" + "；".join(probes))

    def sample(self):
        fd = os.open(self.BUS, os.O_RDWR | os.O_CLOEXEC)
        try:
            if self.address is None:
                self.address = self.initialize(fd)
            else:
                fcntl.ioctl(fd, self.I2C_SLAVE, self.address)
            raw = self.read(fd, self.address, 0x3B, 14)
            x, y, z, temp, gx, gy, gz = struct.unpack(">7h", raw)
            temperature = temp / 333.87 + 21 if self.model == "MPU-6500" else temp / 340.0 + 36.53
            return dict(model=self.model, address=f"0x{self.address:02X}",
                        accel=[round(v / 16384.0, 3) for v in (x, y, z)],
                        gyro=[round(v / 131.0, 2) for v in (gx, gy, gz)],
                        temperature=round(temperature, 2))
        except OSError:
            self.address = None
            raise
        finally:
            os.close(fd)


class MotionSensor(QObject):
    inspectionSample = pyqtSignal("QVariantMap")
    changed = pyqtSignal()
    measured = pyqtSignal(int, object, str)

    def __init__(self):
        super().__init__()
        self.sensor = Mpu6050()
        self.active = False
        self.pending = False
        self.generation = 0
        self.reading = {}
        self.message = "正在检测六轴模块…"
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self.poll)
        self.measured.connect(self.report)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return dict(self.reading, message=self.message)

    @pyqtSlot(bool)
    def set_active(self, active):
        self.active = active
        self.generation += 1
        if active:
            self.timer.setInterval(250)
            self.timer.start()
            self.poll()
        else:
            self.timer.stop()
        self.reading = {}
        self.message = "正在检测六轴模块…"
        self.changed.emit()

    @pyqtSlot()
    def poll(self):
        if self.active and not self.pending:
            self.pending = True
            Thread(target=self.read_sample, args=(self.generation,), daemon=True).start()

    def read_sample(self, generation):
        try:
            reading = self.sensor.sample()
        except OSError as error:
            if error.errno == errno.ENOENT:
                message = "找不到 /dev/i2c-5"
            elif error.errno == errno.ENODEV:
                message = error.strerror
            elif error.errno in (errno.ENXIO, errno.EREMOTEIO):
                message = "未检测到六轴模块，检查供电和 SDA/SCL"
            else:
                message = f"I²C 读取失败（{error.strerror}）"
            self.measured.emit(generation, {}, message)
        else:
            self.measured.emit(generation, reading, "读取正常")

    def report(self, generation, reading, message):
        self.pending = False
        if generation == self.generation and self.active:
            self.inspectionSample.emit(reading)
            self.timer.setInterval(250 if reading else 1200)
            if reading != self.reading or message != self.message:
                self.reading, self.message = reading, message
                self.changed.emit()


RECEIPT = (b"RK3568 USB PRINTER TEST\n"
           b"------------------------------\n"
           b"0123456789  ABCDEFGHIJKLMNOP\n"
           b"DP-628  58 mm\n\n\n")
BAUDS = [9600, 19200, 38400, 57600, 115200]


def usb_printers():
    import usb.core
    import usb.util

    for device in usb.core.find(find_all=True):
        try:
            # Inspect descriptors only. Do not claim interfaces during discovery.
            for cfg in device:
                for intf in cfg:
                    if intf.bInterfaceClass != 7:
                        continue
                    for ep in intf:
                        if (usb.util.endpoint_direction(ep.bEndpointAddress) == usb.util.ENDPOINT_OUT
                                and usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK):
                            yield dict(kind="usb", bus=device.bus, address=device.address,
                                       vendor=device.idVendor, product=device.idProduct,
                                       configuration=cfg.bConfigurationValue, interface=intf.bInterfaceNumber,
                                       alternate=intf.bAlternateSetting, endpoint=ep.bEndpointAddress,
                                       label=f"USB 打印机 {device.idVendor:04X}:{device.idProduct:04X}"
                                             f" · {device.bus}-{device.address}")
                            break
        except usb.core.USBError:
            continue


def usb_serials():
    for name in sorted(Path("/sys/class/tty").glob("tty*")):
        if not name.name.startswith(("ttyUSB", "ttyACM")):
            continue
        device = Path("/dev") / name.name
        if not device.is_char_device():
            continue
        for parent in (name / "device").resolve().parents:
            if (parent / "idVendor").is_file():
                try:
                    identity = [(parent / field).read_text().strip()
                                for field in ("idVendor", "idProduct", "busnum", "devnum")]
                except OSError:
                    break
                yield dict(kind="serial", path=str(device), identity=identity,
                           label=f"USB 串口 {device.name} · {identity[0]}:{identity[1]}")
                break


PRINT_WIDTH = 384


def raster_receipt(image):
    if image.isNull():
        raise ValueError("无法读取打印图像")
    image = image.scaledToWidth(PRINT_WIDTH, Qt.SmoothTransformation)
    mono = image.convertToFormat(QImage.Format_Mono, Qt.DiffuseDither | Qt.PreferDither)
    data = mono.constBits().asstring(mono.sizeInBytes())
    if QColor(mono.color(0)).lightness() < QColor(mono.color(1)).lightness():
        data = data.translate(bytes(range(255, -1, -1)))
    # 384 dots is exactly 48 bytes with no Qt scanline padding.
    receipt = bytearray(b"\x1b@")
    for top in range(0, mono.height(), 32):
        rows = min(32, mono.height() - top)
        receipt.extend(b"\x1dv0\x00" + struct.pack("<HH", PRINT_WIDTH // 8, rows))
        receipt.extend(data[top * mono.bytesPerLine():(top + rows) * mono.bytesPerLine()])
    receipt.extend(b"\n\n\n")
    return bytes(receipt)


def system_receipt(font_family):
    info = BoardInfo()
    info.refresh()
    labels = {"Board": "开发板", "Userspace": "系统", "Kernel": "内核",
              "Uptime": "运行时间", "Processor": "处理器", "RAM available / total": "可用 / 总内存",
              "Debian root free / total": "根分区可用 / 总量", "Default gateway": "网关"}
    lines = ["RK3568 系统信息", time.strftime("%Y-%m-%d %H:%M:%S %Z")]
    for section in info.sections:
        for row in section["rows"]:
            key = row["name"]
            if key in labels or (section["title"] == "Network" and key != "SSH"):
                lines.append(f"{labels.get(key, key)}  {row['value']}")
    font = QFont(font_family)
    font.setPixelSize(21)
    metrics = QFontMetrics(font)
    flags = Qt.AlignLeft | Qt.AlignTop | Qt.TextWrapAnywhere
    rects = []
    top = 6
    for line in lines:
        height = metrics.boundingRect(QRect(0, 0, PRINT_WIDTH - 12, 4096), flags, line).height()
        rects.append(QRect(6, top, PRINT_WIDTH - 12, height))
        top += height + 6
    image = QImage(PRINT_WIDTH, top, QImage.Format_RGB32)
    image.fill(Qt.white)
    painter = QPainter(image)
    painter.setFont(font)
    for rect, line in zip(rects, lines):
        painter.drawText(rect, flags, line)
    painter.end()
    return raster_receipt(image)


def print_usb(job, payload):
    import usb.core
    import usb.util

    device = usb.core.find(bus=job["bus"], address=job["address"],
                           idVendor=job["vendor"], idProduct=job["product"])
    if device is None:
        raise OSError(errno.ENODEV, "打印机已拔出，请重新检测")
    interface = job["interface"]
    try:
        try:
            cfg = device.get_active_configuration()
        except usb.core.USBError as error:
            if error.errno is not None:
                raise
            device.set_configuration(job["configuration"])
        else:
            if cfg.bConfigurationValue != job["configuration"]:
                raise OSError(errno.EBUSY, "打印接口配置已变化，请重新检测")
        usb.util.claim_interface(device, interface)
        if job["alternate"]:
            device.set_interface_altsetting(interface, job["alternate"])
        for start in range(0, len(payload), 2048):
            chunk = payload[start:start + 2048]
            if device.write(job["endpoint"], chunk, timeout=5000) != len(chunk):
                raise OSError(errno.EIO, "仅发送了部分打印数据")
    finally:
        usb.util.dispose_resources(device)


def print_serial(job, baud, payload):
    if not any(current == job for current in usb_serials()):
        raise OSError(errno.ENODEV, "USB 串口已拔出或变化，请重新检测")
    fd = open_uart(job["path"], getattr(termios, f"B{baud}"))
    try:
        deadline = time.monotonic() + 5 + len(payload) * 12 / baud
        remaining = memoryview(payload)
        while remaining:
            if not select([], [fd], [], max(0, deadline - time.monotonic()))[1]:
                raise OSError(errno.ETIMEDOUT, "等待 USB 串口写入超时")
            written = os.write(fd, remaining)
            if not written or time.monotonic() >= deadline:
                raise OSError(errno.ETIMEDOUT, "USB 串口写入超时")
            remaining = remaining[written:]
    finally:
        os.close(fd)


class UsbPrinter(QObject):
    changed = pyqtSignal()
    finished = pyqtSignal(object, str)

    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        font_id = QFontDatabase.addApplicationFont(str(Path(__file__).with_name("VoiceFont.ttf")))
        families = QFontDatabase.applicationFontFamilies(font_id)
        self.font_family = families[0] if families else "sans-serif"
        self.devices = []
        self.selected = -1
        self.baud_index = 0
        self.busy = False
        self.message = "检查打印机电源，再连接 USB 数据线。"
        self.finished.connect(self.report)
        self.detecting = False
        self.initial_scan = True
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.detect)

    @pyqtSlot(bool)
    def set_active(self, active):
        if active:
            self.initial_scan = True
            self.detect()
            self.timer.start()
        else:
            self.timer.stop()

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        selected = self.devices[self.selected] if self.selected >= 0 else {}
        return dict(labels=[item["label"] for item in self.devices], selected=self.selected,
                    serial=selected.get("kind") == "serial", baud=BAUDS[self.baud_index],
                    busy=self.busy, message=self.message)

    @pyqtSlot()
    def detect(self):
        if self.busy or self.detecting:
            return
        self.detecting = True
        Thread(target=self.find_devices, daemon=True).start()

    def find_devices(self):
        try:
            devices = list(usb_printers()) + list(usb_serials())
        except (OSError, ImportError, ValueError) as error:
            self.finished.emit([], f"USB 检测失败（{error}）")
        else:
            self.finished.emit(devices, "选择打印机对应的接口。" if devices else
                               "未发现 USB 打印机，检查独立电源和 USB 数据线。")

    @pyqtSlot(int)
    def select_device(self, index):
        if not self.busy and 0 <= index < len(self.devices):
            self.selected = index
            self.changed.emit()

    @pyqtSlot()
    def next_baud(self):
        self.baud_index = (self.baud_index + 1) % len(BAUDS)
        self.changed.emit()

    @pyqtSlot()
    def print_test(self):
        self.start_job("测试小票", lambda: RECEIPT)

    @pyqtSlot()
    def print_system(self):
        self.start_job("系统信息", lambda: system_receipt(self.font_family))

    @pyqtSlot()
    def print_image(self):
        path = self.studio.path
        if path:
            self.start_job("当前图片", lambda: raster_receipt(QImage(str(path))))

    def start_job(self, title, make_payload):
        if self.busy or self.selected < 0:
            return
        self.busy = True
        self.message = f"正在打印{title}…"
        self.changed.emit()
        Thread(target=self.send, args=(self.devices[self.selected], BAUDS[self.baud_index],
                                      title, make_payload), daemon=True).start()

    def send(self, job, baud, title, make_payload):
        try:
            payload = make_payload()
            if job["kind"] == "usb":
                print_usb(job, payload)
            else:
                print_serial(job, baud, payload)
        except Exception as error:
            self.finished.emit(None, f"{title}发送失败（{error}）")
        else:
            self.finished.emit(None, f"{title}已发送，请查看打印机出纸。")

    def report(self, devices, message):
        if devices is not None:
            self.detecting = False
            if self.busy:
                return
            if devices == self.devices and not self.initial_scan and message.startswith(("未发现", "选择打印机")):
                return
            self.initial_scan = False
            previous = self.devices[self.selected] if self.selected >= 0 else None
            self.devices = devices
            self.selected = devices.index(previous) if previous in devices else -1
            if len(devices) == 1 and devices[0]["kind"] == "usb":
                self.selected = 0
        self.busy = False
        self.message = message
        self.changed.emit()
