"""Read-only SATA and gamepad checks on the two Qt peripheral pages."""
from pathlib import Path
import time

from PyQt5.QtCore import QObject, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

from board_info import read, sata_links, quantity
from fc_game import EvdevInputs


class ExpansionStatus(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.pads = EvdevInputs(pads_only=True)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.page = -1
        self.lines = []

    @pyqtProperty("QStringList", notify=changed)
    def rows(self):
        return self.lines

    @pyqtSlot(int)
    def select(self, page):
        self.timer.stop()
        self.pads.close()
        self.page = page
        if page in (29, 30):
            self.poll()
            self.timer.start(40 if page == 29 else 1200)

    def poll(self):
        if self.page == 29:
            self.pads.poll(time.monotonic())
            labels = {0:"B", 2:"选择", 3:"开始", 4:"↑", 5:"↓", 6:"←", 7:"→", 8:"A"}
            rows = []
            for name, device in sorted(self.pads.devices.items(), key=lambda item:item[1].port):
                title = read(Path("/sys/class/input") / name / "device/name")
                held = "  ".join(labels[b] for b in sorted(self.pads.keys[device.port]))
                rows.append(f"P{device.port+1}  {title}   ·   {held or '等待按键'}")
            if not rows:
                rows.append("等待 USB 手柄，请插入接收器并配对")
        else:
            rows = self.disk_rows()
        if self.lines != rows:
            self.lines = rows
            self.changed.emit()

    @staticmethod
    def disk_rows():
        rows = ["  ·  ".join(pair) for pair in sata_links()] or ["未发现 SATA 控制器"]
        for disk in Path("/sys/class/block").glob("sd*"):
            if (disk / "partition").exists() or not any(p.startswith("ata") for p in disk.resolve().parts):
                continue
            model = read(disk / "device/model")
            sectors = read(disk / "size", "0")
            if sectors.isdigit():
                rows.append(f"{disk.name}  ·  {model}  ·  {quantity(int(sectors)*512)}")
        return rows

    @pyqtSlot(result="QVariantMap")
    def overview(self):
        pads = [read(p / "device/name") for p in Path("/sys/class/input").glob("js*")]
        return dict(pads=pads, disks=self.disk_rows(),
                    camera=Path("/sys/bus/i2c/devices/1-0036/driver").is_symlink())
