"""MPU-6050 on I²C5 and receipt printing for the Qt peripheral pages."""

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


RECEIPT = (b"\x1b@RK3568 DP-628 PRINT TEST\r\n"
           b"------------------------------\r\n"
           b"0123456789  ABCDEFGHIJKLMNOP\r\n"
           b"DP-628  58 mm\r\n\r\n\r\n")
BAUDS = [9600, 19200, 38400, 57600, 115200]


def usb_printers():
    kernel_interfaces = set()
    for entry in sorted(Path("/sys/class/usbmisc").glob("lp*")):
        node = Path("/dev/usb") / entry.name
        interface = entry.resolve().parent.parent
        # Some kernels expose a device link, others only the usbmisc parent.
        if (entry / "device/bInterfaceNumber").is_file():
            interface = (entry / "device").resolve()
        if not node.is_char_device():
            continue
        device = interface.parent
        try:
            bus = int((device / "busnum").read_text())
            address = int((device / "devnum").read_text())
            number = int((interface / "bInterfaceNumber").read_text(), 16)
            vendor = (device / "idVendor").read_text().strip().upper()
            product = (device / "idProduct").read_text().strip().upper()
            bidir = int((interface / "bInterfaceProtocol").read_text(), 16) == 2
        except (OSError, ValueError):
            continue
        kernel_interfaces.add((bus, address, number))
        yield dict(kind="usblp", path=str(node), bus=bus, address=address, bidir=bidir,
                   label=f"USB 打印机 {vendor}:{product} · {entry.name}")
    try:
        import usb.core
        import usb.util
    except ImportError:
        return
    try:
        devices = usb.core.find(find_all=True)
    except usb.core.NoBackendError:
        return
    for device in devices:
        try:
            # Inspect descriptors only. Do not claim interfaces during discovery.
            for cfg in device:
                candidates = {}
                alternate_counts = {}
                for intf in cfg:
                    number = intf.bInterfaceNumber
                    if intf.bInterfaceClass != 7 or (device.bus, device.address, number) in kernel_interfaces:
                        continue
                    alternate_counts[number] = alternate_counts.get(number, 0) + 1
                    endpoints = {}
                    for ep in intf:
                        if usb.util.endpoint_type(ep.bmAttributes) == usb.util.ENDPOINT_TYPE_BULK:
                            endpoints[usb.util.endpoint_direction(ep.bEndpointAddress)] = ep.bEndpointAddress
                    if usb.util.ENDPOINT_OUT not in endpoints:
                        continue
                    input_ep = endpoints.get(usb.util.ENDPOINT_IN)
                    priority = (input_ep is not None and intf.bInterfaceProtocol == 2,
                                input_ep is not None, intf.bAlternateSetting == 0)
                    if number not in candidates or priority > candidates[number][0]:
                        candidates[number] = priority, dict(kind="usb", bus=device.bus, address=device.address,
                                vendor=device.idVendor, product=device.idProduct,
                                configuration=cfg.bConfigurationValue, interface=number,
                                alternate=intf.bAlternateSetting, endpoint=endpoints[usb.util.ENDPOINT_OUT],
                                input=input_ep, label=f"USB 打印机 {device.idVendor:04X}:{device.idProduct:04X}"
                                                      f" · {device.bus}-{device.address}")
                for number, (_, job) in candidates.items():
                    job["set_alternate"] = alternate_counts[number] > 1 or job["alternate"] != 0
                    yield job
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


BOARD_PRINTER_PORT = Path("/dev/ttyS9")
PRINT_WIDTH = 384
RASTER_COMMAND = b"\x1dv0\x00"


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
        receipt.extend(RASTER_COMMAND + struct.pack("<HH", PRINT_WIDTH // 8, rows))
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


PAPER_PRESENT = bytes.fromhex("fe 23 12")
PAPER_OUT = bytes.fromhex("ef 23 1a")
PRINT_DONE = bytes.fromhex("fc 4f 4b")
PRINT_FAILED = bytes.fromhex("fc 6e 6f")


def read_status(read, expected, seconds, tail=b""):
    deadline = time.monotonic() + seconds
    while (remaining := deadline - time.monotonic()) > 0:
        packet = read(remaining)
        if not packet:
            break
        data = tail + packet
        for status in (PAPER_OUT, PRINT_FAILED, expected):
            if status in data:
                return status
        tail = data[-2:]
    return None


def wait_status(read, expected, seconds, tail=b""):
    status = read_status(read, expected, seconds, tail)
    if status in (PAPER_OUT, PRINT_FAILED):
        raise OSError("打印机报告缺纸或打印失败，请检查热敏纸")
    return status == expected


def send_receipt(payload, write, read=None):
    if read:
        write(b"\x10\x04\x01")
        wait_status(read, PAPER_PRESENT, 1)
    write(payload)
    # Completion arrives after the printer has been idle for 500 ms (§9.2).
    return bool(read and wait_status(read, PRINT_DONE, 5 + len(payload) / 4096))


USBLP_GET_BUS_ADDRESS = 0x80085005  # Linux LPIOC_GET_BUS_ADDRESS(sizeof(int[2]))


def print_kernel(job, payload):
    fd = os.open(job["path"], os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    try:
        bus, address = struct.unpack("ii", fcntl.ioctl(fd, USBLP_GET_BUS_ADDRESS, bytes(8)))
        if (bus, address) != (job["bus"], job["address"]):
            raise OSError(errno.ENODEV, "打印机已更换，请重新检测")

        def write(data):
            remaining = memoryview(data)
            deadline = time.monotonic() + 5 + len(data) / 4096
            while remaining:
                if not select([], [fd], [], max(0, deadline - time.monotonic()))[1]:
                    raise OSError(errno.ETIMEDOUT, "等待打印机写入超时")
                try:
                    count = os.write(fd, remaining[:2048])
                except BlockingIOError:
                    continue
                if count <= 0 or time.monotonic() >= deadline:
                    raise OSError(errno.EIO, "打印机写入未完成")
                remaining = remaining[count:]
            if not select([], [fd], [], max(0, deadline - time.monotonic()))[1]:
                raise OSError(errno.ETIMEDOUT, "等待打印机接收超时")

        def read(seconds):
            return os.read(fd, 256) if select([fd], [], [], seconds)[0] else b""

        return send_receipt(payload, write, read if job["bidir"] else None)
    finally:
        os.close(fd)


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
        if job.get("set_alternate", job["alternate"]):
            device.set_interface_altsetting(interface, job["alternate"])

        def write(data):
            for start in range(0, len(data), 2048):
                chunk = data[start:start + 2048]
                if device.write(job["endpoint"], chunk, timeout=5000) != len(chunk):
                    raise OSError(errno.EIO, "仅发送了部分打印数据")

        def read(seconds):
            try:
                return bytes(device.read(job["input"], 256, timeout=max(1, int(seconds * 1000))))
            except usb.core.USBTimeoutError:
                return b""

        return send_receipt(payload, write, read if job.get("input") else None)
    finally:
        usb.util.dispose_resources(device)


def write_serial(fd, baud, data):
    deadline = time.monotonic() + 5 + len(data) * 12 / baud
    remaining = memoryview(data)
    while remaining:
        if not select([], [fd], [], max(0, deadline - time.monotonic()))[1]:
            raise OSError(errno.ETIMEDOUT, "等待串口写入超时")
        try:
            written = os.write(fd, remaining)
        except BlockingIOError:
            continue
        if not written or time.monotonic() >= deadline:
            raise OSError(errno.ETIMEDOUT, "串口写入超时")
        remaining = remaining[written:]


def read_serial(fd, timeout):
    return os.read(fd, 256) if select([fd], [], [], timeout)[0] else b""


def board_column_payload(payload):
    # Validate the launcher's complete raster job before sending any image bytes.
    # Pixel data can contain arbitrary ESC/POS sequences; advance by dimensions.
    pos = 2  # ESC @
    pixels = bytearray()
    row_bytes = PRINT_WIDTH // 8
    while payload.startswith(RASTER_COMMAND, pos):
        if pos + 8 > len(payload):
            raise ValueError("位图命令头不完整")
        width, rows = struct.unpack_from("<HH", payload, pos + 4)
        pos += 8
        end = pos + width * rows
        if width != row_bytes or not rows or end > len(payload):
            raise ValueError("位图宽度、高度或数据长度错误")
        pixels.extend(payload[pos:end])
        pos = end
    if not pixels or payload[pos:] != b"\n\n\n":
        raise ValueError("位图数据结束位置异常")
    # DP-628 §8.1: ESC * 33 takes three MSB-first bytes per column.
    # Set the LF advance to one 24-dot band, then restore default spacing.
    result = bytearray(b"\x1b@\x1b3\x18")
    band_command = b"\x1b*\x21" + struct.pack("<H", PRINT_WIDTH)
    height = len(pixels) // row_bytes
    for top in range(0, height, 24):
        columns = bytearray(PRINT_WIDTH * 3)
        for y in range(min(24, height - top)):
            row_start = (top + y) * row_bytes
            dot = 0x80 >> (y % 8)
            for x in range(PRINT_WIDTH):
                if pixels[row_start + x // 8] & (0x80 >> (x % 8)):
                    columns[3 * x + y // 8] |= dot
        result.extend(band_command)
        result.extend(columns)  # Unused rows in the last band stay white.
        result.append(0x0a)
    result.extend(b"\x1b2")
    result.extend(payload[pos:])
    return result


def send_board_raster(fd, baud, payload):
    stream = board_column_payload(payload)
    tail = b""
    for start in range(0, len(stream), 144):
        write_serial(fd, baud, stream[start:start + 144])
        termios.tcdrain(fd)
        last = start + 144 >= len(stream)
        # §9.6 defaults to feeding two lines after 200 ms idle. Keep inter-block
        # gaps short. §9.2 sends completion after 500 ms idle; ignore prior OKs.
        deadline = time.monotonic() + (.35 if last else .025)
        while (remaining := deadline - time.monotonic()) > 0:
            packet = read_serial(fd, remaining)
            if not packet:
                break
            data = tail + packet
            if PAPER_OUT in data or PRINT_FAILED in data:
                raise OSError("打印机报告缺纸或失败，已停止发送图像")
            tail = data[-2:]
    # Carry split failure frames across the final pacing window. Only a new
    # completion received after the image was sent confirms the job.
    return wait_status(lambda t: read_serial(fd, t), PRINT_DONE, 8, tail=tail)


def query_board_printer(fd, baud):
    write_serial(fd, baud, b"\x10\x04\x01")
    return read_status(lambda t: read_serial(fd, t), PAPER_PRESENT, .8)


def board_printer(baud=9600):
    if not BOARD_PRINTER_PORT.is_char_device():
        return None
    fd = open_uart(BOARD_PRINTER_PORT, getattr(termios, f"B{baud}"), lock=True)
    try:
        status = query_board_printer(fd, baud)
    finally:
        os.close(fd)
    if status in (PAPER_PRESENT, PAPER_OUT):
        paper = "有纸" if status == PAPER_PRESENT else "缺纸"
        return dict(kind="board", baud=baud, label=f"DP-628 · TTL UART9 · {baud} · {paper}")
    return None


def test_board_loopback(baud):
    # Printable challenge without a feed byte. A bridged UART must echo every byte.
    challenge = b"RK" + os.urandom(3).hex().encode("ascii")
    fd = open_uart(BOARD_PRINTER_PORT, getattr(termios, f"B{baud}"), lock=True)
    try:
        write_serial(fd, baud, challenge)
        deadline = time.monotonic() + 1
        received = bytearray()
        while (remaining := deadline - time.monotonic()) > 0:
            packet = read_serial(fd, remaining)
            if not packet:
                break
            received.extend(packet)
            if len(received) > 64:
                break
    finally:
        os.close(fd)
    result = "线路环回通过" if received == challenge else "线路环回未通过"
    raw = received[:64].hex(" ").upper() or "无"
    return f"{result}。发送 {challenge.hex(' ').upper()}，收到 {raw}。"


def print_serial(job, baud, payload, *, one_way_test=False):
    if job["kind"] == "board":
        baud = job["baud"]
        port = BOARD_PRINTER_PORT
    else:
        if not any(current == job for current in usb_serials()):
            raise OSError(errno.ENODEV, "USB 串口已拔出或变化，请重新检测")
        port = job["path"]
    fd = open_uart(port, getattr(termios, f"B{baud}"), lock=job["kind"] == "board")
    try:
        if job["kind"] == "board":
            status = query_board_printer(fd, baud)
            if status == PAPER_OUT:
                raise OSError("DP-628 缺纸，请装好纸后再打印")
            if status == PRINT_FAILED:
                raise OSError("DP-628 报告打印失败，请检查热敏纸")
            if status != PAPER_PRESENT and not one_way_test:
                raise OSError("UART9 未收到有纸应答，请检查打印机供电、TX/RX、共地和波特率")
            if payload.startswith(b"\x1b@\x1dv"):
                return send_board_raster(fd, baud, payload)
        write_serial(fd, baud, payload)
        if job["kind"] == "board":
            # Kernel tty write may return with bytes queued at this baud rate.
            return wait_status(lambda t: read_serial(fd, t), PRINT_DONE, 5 + len(payload) * 12 / baud)
        return False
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
        self.message = "正在检测 DP-628 打印接口。"
        self.finished.connect(self.report)
        self.detecting = False
        self.initial_scan = True
        self.loopback_mode = False
        self.timer = QTimer(self, interval=1500)
        self.timer.timeout.connect(self.detect)

    @pyqtSlot(bool)
    def set_active(self, active):
        if self.loopback_mode:
            self.loopback_mode = False
            self.changed.emit()
        if active:
            self.initial_scan = True
            self.detect()
            self.timer.start()
        else:
            self.timer.stop()

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        selected = self.devices[self.selected] if self.selected >= 0 else {}
        board = selected.get("kind") == "board" or (not selected and BOARD_PRINTER_PORT.is_char_device())
        return dict(labels=[item["label"] for item in self.devices], selected=self.selected, board=board,
                    uart9=BOARD_PRINTER_PORT.is_char_device(), loopback=self.loopback_mode,
                    serial=board or selected.get("kind") == "serial", baud=BAUDS[self.baud_index],
                    busy=self.busy, message=self.message)

    @pyqtSlot()
    def detect(self):
        if self.busy or self.detecting or self.loopback_mode:
            return
        self.detecting = True
        Thread(target=self.find_devices, args=(BAUDS[self.baud_index],), daemon=True).start()

    def find_devices(self, baud):
        try:
            devices = list(usb_printers()) + list(usb_serials())
        except (OSError, ImportError, ValueError) as error:
            devices = []
            message = f"USB 检测失败（{error}）"
        else:
            message = "未发现打印机；请检查电源、USB 或 TTL 连线及波特率。"
        try:
            printer = board_printer(baud)
        except OSError as error:
            message = f"UART9 检测失败（{error}）"
        else:
            if printer:
                devices.append(printer)
        self.finished.emit(devices, "选择打印机对应的接口。" if devices else message)

    @pyqtSlot(int)
    def select_device(self, index):
        if not self.busy and 0 <= index < len(self.devices):
            self.selected = index
            self.changed.emit()

    @pyqtSlot()
    def next_baud(self):
        self.baud_index = (self.baud_index + 1) % len(BAUDS)
        if self.selected >= 0 and self.devices[self.selected]["kind"] == "board":
            self.devices.pop(self.selected)
            self.selected = -1
        self.detect()
        self.changed.emit()

    @pyqtSlot(bool)
    def prepare_loopback(self, ready):
        if self.busy:
            return
        self.loopback_mode = ready
        self.message = ("等待接线确认。" if ready else "已结束线路自检，正在重新检测。")
        self.changed.emit()
        if not ready:
            self.initial_scan = True
            self.detect()

    @pyqtSlot()
    def run_loopback(self):
        if self.loopback_mode and not self.busy:
            self.start_diagnostic(True)

    @pyqtSlot()
    def print_one_line(self):
        if not self.loopback_mode and not self.busy:
            self.start_diagnostic(False)

    def start_diagnostic(self, loopback):
        self.busy = True
        self.message = "正在比对 UART9 收发…" if loopback else "正在试打一行…"
        self.changed.emit()
        Thread(target=self.diagnostic_worker, args=(loopback, BAUDS[self.baud_index]), daemon=True).start()

    def diagnostic_worker(self, loopback, baud):
        try:
            if loopback:
                message = test_board_loopback(baud)
            else:
                confirmed = print_serial({"kind": "board", "baud": baud}, baud,
                                         b"\x1b@RK3568 TTL TEST\r\n", one_way_test=True)
                message = ("打印机已确认单行试打完成。" if confirmed else
                           "已发送一行，打印状态未确认。请查看纸上是否有 RK3568 TTL TEST。")
        except Exception as error:
            message = f"UART9 操作失败（{error}）"
        self.finished.emit(None, message)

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
        if self.busy or self.loopback_mode or self.selected < 0:
            return
        self.busy = True
        self.message = f"正在打印{title}…"
        self.changed.emit()
        Thread(target=self.send, args=(self.devices[self.selected], BAUDS[self.baud_index],
                                      title, make_payload), daemon=True).start()

    def send(self, job, baud, title, make_payload):
        try:
            payload = make_payload()
            confirmed = False
            if job["kind"] == "usblp":
                confirmed = print_kernel(job, payload)
            elif job["kind"] == "usb":
                confirmed = print_usb(job, payload)
            else:
                confirmed = print_serial(job, baud, payload)
        except Exception as error:
            self.finished.emit(None, f"{title}发送失败（{error}）")
        else:
            self.finished.emit(None, f"打印机确认{title}打印完成。" if confirmed else
                               f"{title}已发送，未收到完成回执，请查看出纸。")

    def report(self, devices, message):
        if devices is not None:
            self.detecting = False
            devices = [d for d in devices if d["kind"] != "board" or d["baud"] == BAUDS[self.baud_index]]
            if self.busy or self.loopback_mode:
                return
            if devices == self.devices and not self.initial_scan and message.startswith(("未发现", "选择打印机")):
                return
            self.initial_scan = False
            previous = self.devices[self.selected] if self.selected >= 0 else None
            self.devices = devices
            self.selected = devices.index(previous) if previous in devices else -1
            if len(devices) == 1 and devices[0]["kind"] in ("usb", "usblp", "board"):
                self.selected = 0
        self.busy = False
        self.message = message
        self.changed.emit()
