"""Summarize online interfaces and choose the address for LAN remote access."""

from pathlib import Path
import subprocess
from threading import Thread

from PyQt5.QtCore import QObject, QTimer, Qt, pyqtProperty, pyqtSignal, pyqtSlot

from board_info import read
from hotspot import ADDRESS, INTERFACE, RUNTIME, SSID
from wifi_settings import ssid_bytes, wifi_status

MANAGEMENT_IP = "172.27.64.2"
BUSYBOX = Path(__file__).with_name("bin") / "busybox"


class NetworkStatus(QObject):
    changed = pyqtSignal()
    sampled = pyqtSignal(object)

    def __init__(self, parent):
        super().__init__(parent)
        self._lines = ["网络未连接"]
        self.lan_ip = ""
        self.lan_network = ""
        self.pending = False
        self.sampled.connect(self.apply, Qt.QueuedConnection)
        self.timer = QTimer(self, interval=2000)
        self.timer.timeout.connect(self.refresh)
        self.refresh()
        self.timer.start()

    @pyqtProperty("QStringList", notify=changed)
    def lines(self):
        return self._lines

    def refresh(self):
        if self.pending:
            return
        self.pending = True
        Thread(target=self.poll, daemon=True).start()

    def poll(self):
        try:
            result = self.snapshot()
        except (OSError, ValueError):
            result = None
        self.sampled.emit(result)

    @staticmethod
    def snapshot():
        try:
            addresses = subprocess.check_output(
                [str(BUSYBOX), "ip", "-o", "-f", "inet", "addr", "show", "scope", "global"],
                text=True, stderr=subprocess.DEVNULL, timeout=0.5,
            )
        except (OSError, subprocess.SubprocessError):
            addresses = ""
        ips = {}
        for row in addresses.splitlines():
            fields = row.split()
            if len(fields) >= 4 and fields[2] == "inet":
                ips.setdefault(fields[1], []).append(fields[3].split("/")[0])

        lines = []
        candidates = {}
        mode = read(RUNTIME / "state")
        wlan_ip = next(iter(ips.get(INTERFACE, [])), "")
        if mode == "ap":
            lines.append(f"Wi-Fi AP · {SSID}    {wlan_ip}" if wlan_ip else "Wi-Fi AP · 正在配置 IP")
            if wlan_ip == ADDRESS:
                candidates[INTERFACE] = (wlan_ip, f"连接板端热点 {SSID}")
        elif mode in ("starting-ap", "returning-sta"):
            lines.append("Wi-Fi · 正在切换模式")
        else:
            try:
                wifi = wifi_status()
            except OSError:
                wifi = {}
            if wifi.get("wpa_state") == "COMPLETED":
                ssid = ssid_bytes(wifi.get("ssid", "")).decode(errors="replace")
                short_ssid = ssid[:18] + ("…" if len(ssid) > 18 else "")
                lines.append(f"Wi-Fi · {short_ssid}    {wlan_ip or '正在获取 IP'}")
                if wlan_ip and wlan_ip != ADDRESS:
                    candidates[INTERFACE] = (wlan_ip, f"连接与开发板相同的 Wi-Fi（{ssid}）")

        wired = []
        for interface in sorted(Path("/sys/class/net").glob("eth*")):
            if read(interface / "carrier") != "1":
                continue
            assigned = ips.get(interface.name, [])
            lan_ip = next((ip for ip in assigned if ip != MANAGEMENT_IP), "")
            if lan_ip:
                candidates[interface.name] = (lan_ip, "连接与开发板同一个局域网")
            role = " · 管理链路" if assigned == [MANAGEMENT_IP] else ""
            wired.append(f"{interface.name}{role}    {', '.join(assigned) or '无 IP'}")
        if wired:
            lines.append("有线 · " + "   /   ".join(wired))

        default = next((fields[0] for row in read("/proc/net/route").splitlines()[1:]
                        if len(fields := row.split()) > 1 and fields[1] == "00000000"), "")
        if mode == "ap" and INTERFACE in candidates:
            selected = candidates[INTERFACE]
        else:
            selected = candidates.get(default) or next(iter(candidates.values()), ("", ""))
        lines = lines or ["网络未连接"]
        return lines, selected

    @pyqtSlot(object)
    def apply(self, snapshot):
        self.pending = False
        if snapshot is None:
            return
        lines, selected = snapshot
        if (lines, *selected) != (self._lines, self.lan_ip, self.lan_network):
            self._lines = lines
            self.lan_ip, self.lan_network = selected
            self.changed.emit()
