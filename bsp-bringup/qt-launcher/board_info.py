"""Read the running RK3568 system from procfs and sysfs for the Qt panel."""
import fcntl
import os
from pathlib import Path
import platform
import socket
import struct
import time

from PyQt5.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot


def read(path, default=""):
    try:
        return Path(path).read_text().strip("\x00\n ")
    except OSError:
        return default


def quantity(size):
    if size >= 1024**3:
        return f"{size / 1024**3:.2f} GiB"
    return f"{size / 1024**2:.1f} MiB"


def ipv4(interface):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            request = struct.pack("256s", interface.encode()[:15])
            return socket.inet_ntoa(fcntl.ioctl(sock.fileno(), 0x8915, request)[20:24])
    except OSError:
        return ""


def sata_links():
    links = []
    for link in sorted(Path("/sys/class/ata_link").glob("link*")):
        speed = read(link / "sata_spd")
        links.append(("SATA " + link.name, speed if speed and speed != "<unknown>" else "等待硬盘链路"))
    return links


class BoardInfo(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.sections = []
        self.timestamp = ""

    @pyqtProperty("QVariantList", notify=changed)
    def groups(self):
        return self.sections

    @pyqtProperty(str, notify=changed)
    def updated(self):
        return self.timestamp

    @pyqtSlot()
    def refresh(self):
        sections = []

        def add(title, rows):
            sections.append({"title": title, "rows": [
                {"name": name, "value": value} for name, value in rows if value
            ]})

        os_pretty = next((line.partition("=")[2].strip('"') for line in
                          read("/etc/os-release").splitlines() if line.startswith("PRETTY_NAME=")), "")
        uptime = read("/proc/uptime", "0").split()
        seconds = int(float(uptime[0])) if uptime else 0
        load = read("/proc/loadavg").split()[:3]
        add("System", [
            ("Board", "LubanCat 2N · Rockchip RK3568"),
            ("Device tree", read("/proc/device-tree/model")),
            ("Userspace", os_pretty),
            ("Kernel", f"Linux {platform.release()} · {platform.machine()}"),
            ("Host", platform.node()),
            ("Uptime", f"{seconds // 86400}d {seconds // 3600 % 24:02d}h {seconds // 60 % 60:02d}m"),
            ("Load (1 / 5 / 15 min)", " / ".join(load)),
        ])

        memory = {line.partition(":")[0]: int(line.partition(":")[2].split()[0]) * 1024
                  for line in read("/proc/meminfo").splitlines() if ":" in line and line.partition(":")[2].split()}
        clocks = []
        for policy in sorted(Path("/sys/devices/system/cpu/cpufreq").glob("policy*")):
            speed = read(policy / "scaling_cur_freq")
            if speed.isdecimal():
                clocks.append(f"{int(speed) / 1000:.0f} MHz · {read(policy / 'scaling_governor', 'unknown')}")
        add("CPU & memory", [
            ("Processor", f"Arm Cortex-A55 · {os.cpu_count() or '?'} logical CPUs"),
            ("Frequency / governor", " / ".join(clocks) or "Unavailable via cpufreq"),
            ("RAM available / total", f"{quantity(memory.get('MemAvailable', 0))} / {quantity(memory.get('MemTotal', 0))}"),
            ("Swap total", quantity(memory.get("SwapTotal", 0))),
        ])

        drives = []
        for dev in sorted(Path("/sys/class/block").glob("*")):
            if (dev / "partition").exists() or not dev.name.startswith(("mmcblk", "sd", "nvme")):
                continue
            if not read(dev / "size", "0").isdecimal():
                continue
            size = int(read(dev / "size", "0")) * 512
            if size:
                kind = read(dev / "device/type") or read(dev / "device/model").strip()
                if dev.name.startswith("sd"):
                    bus = "USB" if any(part.startswith("usb") for part in dev.resolve().parts) else (
                        "SATA" if any(part.startswith("ata") for part in dev.resolve().parts) else "SCSI")
                    kind = bus + " " + read(dev / "device/model").strip()
                drives.append((dev.name, f"{kind + ' · ' if kind else ''}{quantity(size)}"))
        drives.extend(sata_links())
        for label, mount in (("Debian root free / total", "/"), ("AI model storage free / total", "/opt/edge-ai")):
            if os.path.ismount(mount):
                stat = os.statvfs(mount)
                drives.append((label, f"{quantity(stat.f_bavail * stat.f_frsize)} / {quantity(stat.f_blocks * stat.f_frsize)}"))
        add("Storage", drives or [("Status", "No storage data")])

        network = []
        for interface in sorted(Path("/sys/class/net").glob("*")):
            if interface.name == "lo":
                continue
            link = read(interface / "operstate", "unknown")
            speed = read(interface / "speed") if link == "up" and not interface.name.startswith("wl") else ""
            address = ipv4(interface.name)
            info = [link, f"{speed} Mb/s" if speed.isdecimal() else "", address]
            network.append((interface.name, " · ".join(filter(None, info))))
        for line in read("/proc/net/route").splitlines()[1:]:
            route = line.split()
            if len(route) > 3 and route[1] == "00000000":
                gateway = socket.inet_ntoa(bytes.fromhex(route[2])[::-1])
                network.append(("Default gateway", f"{gateway} · {route[0]}"))
        if Path("/etc/ssh/sshd_config.rk3568").exists():
            ssh_pid = read("/run/sshd-rk3568.pid")
            ssh_running = ssh_pid.isdecimal() and read(f"/proc/{ssh_pid}/comm") == "sshd"
            network.append(("SSH", "Listening · TCP 22 · boardterm" if ssh_running else "Stopped"))
        add("Network", network or [("Status", "No interfaces")])

        thermal = []
        for zone in sorted(Path("/sys/class/thermal").glob("thermal_zone*")):
            temp = read(zone / "temp")
            if temp.lstrip("-").isdecimal():
                thermal.append((read(zone / "type", zone.name), f"{int(temp) / 1000:.1f} °C"))
        if not thermal:
            thermal.append(("Temperature", "No thermal zone exported"))
        npu = Path("/sys/bus/platform/devices/fde40000.npu/driver")
        npu_irq = next((line.split(":", 1)[0].strip() for line in read("/proc/interrupts").splitlines()
                        if "fde40000.npu" in line), "")
        npu_frequency = read("/sys/class/devfreq/fde40000.npu/cur_freq")
        thermal.extend([
            ("NPU driver", "Bound" if npu.exists() else "Unavailable"),
            ("NPU frequency", f"{int(npu_frequency) / 1000000:.0f} MHz" if npu_frequency.isdecimal() else ""),
            ("NPU interrupt", npu_irq),
            ("AI models", "Ready" if Path("/opt/edge-ai/run-demo.sh").is_file() else "Unavailable"),
        ])
        add("Thermal & NPU", thermal)

        peripherals = []
        for connector in sorted(Path("/sys/class/drm").glob("card*-*")):
            status = read(connector / "status")
            if status:
                modes = read(connector / "modes").splitlines()
                peripherals.append((connector.name, f"{status} · {modes[0]}" if status == "connected" and modes else status))
        for node in sorted(Path("/sys/class/video4linux").glob("v4l-subdev*")):
            name = read(node / "name")
            if name:
                peripherals.append((node.name, name))
        audio = [line.strip() for line in read("/proc/asound/pcm").splitlines()]
        peripherals.extend(("Audio", line) for line in audio)
        for rtc in sorted(Path("/sys/class/rtc").glob("rtc*")):
            peripherals.append((rtc.name, read(rtc / "name")))
        for sensor in sorted(Path("/sys/bus/iio/devices").glob("iio:device*")):
            peripherals.append((sensor.name, read(sensor / "name")))
        for chip in sorted(Path("/sys/class/pwm").glob("pwmchip*")):
            if (chip / "device").exists():
                peripherals.append((chip.name, (chip / "device").resolve().name))
        add("Display & peripherals", peripherals or [("Status", "No peripheral data")])

        self.sections = sections
        self.timestamp = time.strftime("%H:%M:%S")
        self.changed.emit()
