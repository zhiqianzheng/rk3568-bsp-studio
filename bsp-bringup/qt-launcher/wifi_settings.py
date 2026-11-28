"""Qt interface to the board's existing wpa_supplicant and DHCP service."""

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import socket
import ssl
import statistics
import sys
import time

from PyQt5.QtCore import QObject, QProcess, QTimer, pyqtProperty, pyqtSignal, pyqtSlot

INTERFACE = "wlan0"
CONTROL = "/run/wpa_supplicant/" + INTERFACE
DHCPC_PID = Path("/run/board-wifi-dhcp.pid")
SPEED_HOST = "speed.cloudflare.com"


def ssid_bytes(text):
    parts = re.split(r'(\\x[0-9a-fA-F]{2}|\\[\\nrt"e])', text)
    escapes = {"\\n": b"\n", "\\r": b"\r", "\\t": b"\t", "\\e": b"\x1b"}
    return b"".join(bytes.fromhex(part[2:]) if part.startswith("\\x") and len(part) == 4
                    else escapes.get(part, part[1:].encode() if i % 2 else part.encode())
                    for i, part in enumerate(parts))


def request(command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(0.25)
        client.bind(b"")
        client.connect(CONTROL)
        client.send(command.encode())
        return client.recv(65536).decode(errors="replace").rstrip("\n")


def checked(command):
    reply = request(command)
    if reply.startswith("FAIL") or reply == "UNKNOWN COMMAND":
        raise OSError("Wi-Fi 服务拒绝操作")
    return reply


def wifi_status():
    return dict(line.split("=", 1) for line in request("STATUS").splitlines() if "=" in line)


def profiles():
    return [row.split("\t") for row in request("LIST_NETWORKS").splitlines()[1:]
            if row.count("\t") >= 3]


def security_type(flags):
    if "PSK" in flags:
        return "WPA2"
    if "SAE" in flags:
        return "WPA3"
    if any(flag in flags for flag in ("WEP", "WPA", "EAP", "OWE", "RSN", "PRIVACY", "WAPI")):
        return "unsupported"
    return "open"


def dhcp(signum):
    try:
        pid = int(DHCPC_PID.read_text())
        if pid > 1 and INTERFACE.encode() in Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0"):
            os.kill(pid, signum)
    except (OSError, ValueError):
        pass


class WifiSettings(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.active = False
        self.networks = []
        self.status = {}
        self.message = ""
        self.scanning = False
        self.pending = None
        self.deadline = 0
        self.result = {}
        self.internet_result = ""
        self.probe = QProcess(self)
        self.probe.finished.connect(self.probe_finished)
        self.probe.errorOccurred.connect(self.probe_error)
        self.probe_timeout = QTimer(self, singleShot=True, interval=12500)
        self.probe_timeout.timeout.connect(self.probe.kill)
        self.speed = QProcess(self)
        self.speed.finished.connect(self.speed_finished)
        self.speed.errorOccurred.connect(self.speed_error)
        self.speed_deadline = QTimer(self, singleShot=True, interval=55000)
        self.speed_deadline.timeout.connect(self.speed.kill)
        self.timer = QTimer(self, interval=800)
        self.timer.timeout.connect(self.refresh)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        connected = self.status.get("wpa_state") == "COMPLETED"
        return dict(networks=self.networks, connected=connected, probing=self.probe.state() != QProcess.NotRunning, internet=self.internet_result,
                    ssid=self.status.get("ssid", "") if connected else "",
                    ip=self.status.get("ip_address", "") if connected else "",
                    message=self.message, busy=self.scanning or self.pending is not None,
                    testing=self.speed.state() != QProcess.NotRunning, result=self.result)

    @pyqtSlot(bool)
    def set_active(self, active):
        self.active = active
        if active:
            self.timer.start()
            self.refresh()
            self.scan()
        elif self.pending is None:
            self.scanning = False
            self.timer.stop()

    @pyqtSlot()
    def scan(self):
        if self.scanning or self.pending:
            return
        try:
            reply = request("SCAN")
            if reply not in ("OK", "FAIL-BUSY"):
                raise OSError()
            self.scanning = True
            self.deadline = time.monotonic() + 4
            self.message = "正在扫描附近网络…"
        except OSError:
            self.message = "Wi-Fi 服务尚未就绪"
        self.changed.emit()

    def read_scan_results(self):
        saved = {ssid_bytes(row[1]) for row in profiles()}
        entries = {}
        for line in request("SCAN_RESULTS").splitlines()[1:]:
            columns = line.split("\t", 4)
            if len(columns) != 5 or not columns[4]:
                continue
            _, _, signal_dbm, flags, name = columns
            raw = ssid_bytes(name)
            if not 1 <= len(raw) <= 32:
                continue
            auth = security_type(flags)
            key = (raw, auth)
            if key not in entries or entries[key]["signal"] < int(signal_dbm):
                entries[key] = dict(name=raw.decode(errors="replace"), ssid=raw.hex(),
                                    signal=int(signal_dbm), auth=auth, saved=raw in saved)
        return sorted(entries.values(), key=lambda entry: -entry["signal"])

    @pyqtSlot(str, str, str)
    def connect_wifi(self, ssid, auth, password):
        if self.pending or self.scanning or not any(
                entry["ssid"] == ssid and entry["auth"] == auth for entry in self.networks):
            return
        if any(char in password for char in ("\0", "\r", "\n")):
            self.message = "密码包含无效字符"
            self.changed.emit()
            return
        self.result = {}
        netid = None
        created = False
        original = []
        selected = False
        try:
            raw = bytes.fromhex(ssid)
            known = profiles()
            original = [row[0] for row in known if "DISABLED" not in row[3]]
            matches = [row[0] for row in known if ssid_bytes(row[1]) == raw]
            if matches and not password:
                netid = matches[0]
            elif ((auth == "WPA2" and 8 <= len(password.encode()) <= 63) or
                  (auth == "WPA3" and 1 <= len(password.encode()) <= 63) or auth == "open"):
                netid = checked("ADD_NETWORK")
                created = True
                checked(f"SET_NETWORK {netid} ssid {ssid}")
                if auth == "WPA2":
                    psk = hashlib.pbkdf2_hmac("sha1", password.encode(), raw, 4096, 32).hex()
                    checked(f"SET_NETWORK {netid} key_mgmt WPA-PSK")
                    checked(f"SET_NETWORK {netid} psk {psk}")
                elif auth == "WPA3":
                    # The supplicant parses the outer quotes and keeps everything between them.
                    checked(f"SET_NETWORK {netid} key_mgmt SAE")
                    checked(f"SET_NETWORK {netid} ieee80211w 2")
                    checked(f'SET_NETWORK {netid} sae_password "{password}"')
                else:
                    checked(f"SET_NETWORK {netid} key_mgmt NONE")
            else:
                self.message = "WPA2 密码需为 8～63 字节" if auth == "WPA2" else "请检查密码或网络加密方式"
                return
            if self.status.get("wpa_state") == "COMPLETED" and self.status.get("id") == netid:
                self.message = "已连接此网络"
                return
            checked(f"SELECT_NETWORK {netid}")
            selected = True
            dhcp(signal.SIGUSR2)
            self.pending = (netid, created, original, matches)
            self.deadline = time.monotonic() + 25
            self.message = "正在连接…"
        except (OSError, ValueError):
            if created and not selected:
                try:
                    request(f"REMOVE_NETWORK {netid}")
                except OSError:
                    pass
            self.message = "无法开始连接，请重新扫描"
        finally:
            self.changed.emit()

    def finish_connect(self, success):
        netid, created, original, matches = self.pending
        self.pending = None
        if not success:
            if created:
                request(f"REMOVE_NETWORK {netid}")
            elif netid not in original:
                request(f"DISABLE_NETWORK {netid}")
            for old in original:
                request(f"ENABLE_NETWORK {old}")
            request("RECONNECT")
            dhcp(signal.SIGUSR1)
            self.message = "连接超时，请检查密码和信号"
            return
        dhcp(signal.SIGUSR1)
        priorities = []
        for row in profiles():
            if row[0] != netid:
                priority = request(f"GET_NETWORK {row[0]} priority")
                priorities.append(int(priority) if priority.lstrip("-").isdigit() else 0)
        checked(f"SET_NETWORK {netid} priority {max(priorities, default=0) + 1}")
        for old in original:
            if old != netid and old not in matches:
                request(f"ENABLE_NETWORK {old}")
        if created:
            for old in matches:
                request(f"REMOVE_NETWORK {old}")
        checked("SAVE_CONFIG")
        self.message = "已连接并保存，正在获取 IP 地址"

    def refresh(self):
        try:
            self.status = wifi_status()
            if self.scanning and time.monotonic() >= self.deadline:
                self.networks = self.read_scan_results()
                self.scanning = False
                self.message = "请选择网络" if self.networks else "未发现附近网络，请重新扫描"
            if self.pending:
                connected = self.status.get("wpa_state") == "COMPLETED" and self.status.get("id") == self.pending[0]
                if connected or time.monotonic() >= self.deadline:
                    self.finish_connect(connected)
            if self.status.get("ip_address") and self.message == "已连接并保存，正在获取 IP 地址":
                self.message = "已连接并保存"
        except (OSError, ValueError):
            if self.pending is None:
                self.scanning = False
                self.message = "Wi-Fi 服务操作失败，请重试"
            elif time.monotonic() >= self.deadline:
                self.pending = None
                self.message = "Wi-Fi 服务失去响应，请重试"
        if not self.active and self.pending is None:
            self.timer.stop()
        self.changed.emit()

    @pyqtSlot()
    def start_speed(self):
        if self.speed.state() != QProcess.NotRunning or not self.state["ip"] or self.pending:
            return
        self.result = {}
        self.message = "正在测量公网延迟、下载和上传速度…"
        self.speed.start(sys.executable, [str(Path(__file__).resolve()), "--speed"])
        self.speed_deadline.start()
        self.changed.emit()

    def speed_finished(self, code, _status):
        self.speed_deadline.stop()
        output = bytes(self.speed.readAllStandardOutput())
        error = bytes(self.speed.readAllStandardError())
        try:
            if code:
                raise ValueError()
            self.result = json.loads(output)
            self.message = "测速完成"
        except ValueError:
            self.message = ("测速服务器的证书校验失败，请检查系统时间"
                            if b"CERTIFICATE_VERIFY_FAILED" in error
                            else "测速失败，请检查公网连通性后重试")
        self.changed.emit()

    def speed_error(self, error):
        if error == QProcess.FailedToStart:
            self.speed_finished(1, None)

    @pyqtSlot()
    def test_internet(self):
        if self.probe.state() != QProcess.NotRunning:
            return
        self.internet_result = "正在测试公网 HTTPS…"
        self.probe.start(sys.executable, [str(Path(__file__).resolve()), "--internet"])
        self.probe_timeout.start()
        self.changed.emit()

    def probe_error(self, error):
        if error == QProcess.FailedToStart:
            self.probe_finished(1, None)

    def probe_finished(self, code, _status):
        self.probe_timeout.stop()
        output = bytes(self.probe.readAllStandardOutput()).decode().strip()
        self.internet_result = output if not code and output else "检测未完成或已超时"
        self.changed.emit()

    def shutdown(self):
        if self.probe.state() != QProcess.NotRunning:
            self.probe.kill()
            self.probe.waitForFinished(1000)
        if self.speed.state() != QProcess.NotRunning:
            self.speed.kill()
            self.speed.waitForFinished(1000)


def wifi_socket(address, timeout, _source_address=None):
    for family, kind, proto, _, endpoint in socket.getaddrinfo(
            *address, family=socket.AF_INET, type=socket.SOCK_STREAM):
        conn = socket.socket(family, kind, proto)
        try:
            conn.settimeout(timeout)
            conn.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, INTERFACE.encode() + b"\0")
            conn.connect(endpoint)
            return conn
        except OSError:
            conn.close()
    raise OSError("Cannot connect over wlan0")


def measure_speed():
    def transfer(method, path, body=None):
        connection = http.client.HTTPSConnection(SPEED_HOST, timeout=20)
        connection._create_connection = wifi_socket
        try:
            connection.connect()
            start = time.monotonic()
            connection.request(method, path, body=body, headers={
                "Origin": f"https://{SPEED_HOST}",
                "User-Agent": "Mozilla/5.0",
            })
            with connection.getresponse() as response:
                if response.status != 200:
                    raise OSError(f"HTTP {response.status}")
                first_byte = time.monotonic()
                total = 0
                while block := response.read(65536):
                    total += len(block)
            return total, first_byte - start, time.monotonic() - start
        finally:
            connection.close()

    def download(size):
        return transfer("GET", f"/__down?bytes={size}&r={time.monotonic_ns()}")

    latency = statistics.median(download(0)[1] for _ in range(3))
    downloaded, _, elapsed = download(12_000_000)
    if downloaded != 12_000_000:
        raise OSError("Incomplete speed-test payload")
    upload_bytes = 4_000_000
    _, _, upload_elapsed = transfer("POST", "/__up", bytes(upload_bytes))
    return dict(latency=round(latency * 1000), down=round(downloaded * 8e-6 / elapsed, 1),
                up=round(upload_bytes * 8e-6 / upload_elapsed, 1))


if __name__ == "__main__" and sys.argv[1:] == ["--speed"]:
    print(json.dumps(measure_speed()))

def internet_status():
    failure = "公网检测站点不可达"
    for host, path in (("connectivitycheck.platform.hicloud.com", "/generate_204"),
                       ("cp.cloudflare.com", "/generate_204")):
        conn = http.client.HTTPSConnection(host, timeout=4)
        try:
            start = time.monotonic()
            conn.request("GET", path)
            response = conn.getresponse()
            if response.status == 204:
                return f"公网正常 · HTTPS {round((time.monotonic() - start) * 1000)} ms"
            failure = "检测响应异常，网络可能需要登录"
        except ssl.SSLCertVerificationError:
            failure = "证书校验失败，请检查系统日期"
        except socket.gaierror:
            failure = "域名解析失败，请检查 DNS"
        except OSError:
            pass
        finally:
            conn.close()
    return failure


if __name__ == "__main__" and sys.argv[1:] == ["--internet"]:
    print(internet_status())
