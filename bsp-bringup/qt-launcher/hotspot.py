"""Local hotspot configuration, client diagnostics and phone verification page."""

from http.server import BaseHTTPRequestHandler, HTTPServer
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import sys
import time

INTERFACE = "wlan0"
SSID = "RK3568-AP"
ADDRESS = "192.168.50.1"
PORT = 8080
NETWORK = ipaddress.IPv4Network(ADDRESS + "/24", strict=False)
RUNTIME = Path("/run/board-wifi")
PASSWORD = Path("/etc/board-hotspot.pass")
HTTP_CLIENTS = RUNTIME / "http-clients.json"
LEASE = struct.Struct("!I4s6s20s2x")


def write_atomic(path, data):
    temporary = path.with_suffix(".new")
    with temporary.open("w", encoding="utf-8") as output:
        output.write(data)
    temporary.replace(path)


def prepare():
    os.umask(0o077)
    if not PASSWORD.exists():
        write_atomic(PASSWORD, secrets.token_urlsafe(12) + "\n")
    password = PASSWORD.read_text().strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{8,63}", password):
        raise ValueError("Invalid hotspot passphrase file")
    write_atomic(RUNTIME / "hostapd.conf", f"""interface={INTERFACE}
driver=nl80211
ctrl_interface={RUNTIME}/hostapd
ssid={SSID}
hw_mode=g
channel=6
ieee80211n=1
wmm_enabled=1
auth_algs=1
wpa=2
wpa_key_mgmt=WPA-PSK
rsn_pairwise=CCMP
wpa_passphrase={password}
ap_isolate=1
max_num_sta=8
""")
    write_atomic(HTTP_CLIENTS, "{}")


def control(command):
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as client:
        client.settimeout(0.18)
        client.bind(b"")
        client.connect(str(RUNTIME / "hostapd" / INTERFACE))
        client.send(command.encode())
        return client.recv(16384).decode(errors="replace")


def authorized_stations():
    command = "STA-FIRST"
    for _ in range(8):
        reply = control(command).splitlines()
        if not reply or not re.fullmatch(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}", reply[0], re.I):
            return
        mac = reply[0].lower()
        fields = dict(line.split("=", 1) for line in reply[1:] if "=" in line)
        if "[AUTHORIZED]" in fields.get("flags", ""):
            yield mac
        command = "STA-NEXT " + mac


def leases():
    try:
        data = (RUNTIME / "udhcpd.leases").read_bytes()
    except OSError:
        return {}
    if len(data) < 8:
        return {}
    timestamp = struct.unpack_from("!q", data)[0]
    result = {}
    for expiry, address, mac, name in LEASE.iter_unpack(data[8:len(data) - (len(data) - 8) % LEASE.size]):
        if any(mac) and expiry + timestamp > time.time():
            result[mac.hex(":")] = (socket.inet_ntoa(address), name.split(b"\0", 1)[0].decode(errors="replace"))
    return result


def arp_neighbors():
    result = {}
    for line in Path("/proc/net/arp").read_text().splitlines()[1:]:
        ip, _, flags, mac, _, device = line.split()
        if device == INTERFACE and int(flags, 16) & 2 and ipaddress.IPv4Address(ip) in NETWORK:
            result[mac] = ip
    return result


def arp_replies(clients):
    if not clients:
        return set()
    local_mac = bytes.fromhex(Path(f"/sys/class/net/{INTERFACE}/address").read_text().strip().replace(":", ""))
    local_ip = socket.inet_aton(ADDRESS)
    arp_header = struct.pack("!HHBB", 1, 0x0800, 6, 4)
    internet_to_mac = {socket.inet_aton(ip): bytes.fromhex(mac.replace(":", "")) for mac, ip in clients.items()}
    replies = set()
    with socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(0x0806)) as sock:
        sock.bind((INTERFACE, 0x0806))
        for ip, mac in internet_to_mac.items():
            sock.send(mac + local_mac + b"\x08\x06" + arp_header + b"\x00\x01"
                      + local_mac + local_ip + bytes(6) + ip)
        deadline = time.monotonic() + 0.8
        while len(replies) < len(clients):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            sock.settimeout(remaining)
            try:
                frame = sock.recv(1600)
            except TimeoutError:
                break
            sender_ip, sender_mac = frame[28:32], frame[22:28]
            if (frame[12:22] == b"\x08\x06" + arp_header + b"\x00\x02"
                    and internet_to_mac.get(sender_ip) == sender_mac
                    and frame[32:42] == local_mac + local_ip):
                replies.add(sender_mac.hex(":"))
    return replies


def probe():
    stations = list(authorized_stations())
    addresses = leases()
    try:
        active = json.loads(HTTP_CLIENTS.read_text())
    except (OSError, ValueError):
        active = {}
    neighbors = arp_neighbors()
    clients = {mac: addresses.get(mac, (neighbors.get(mac, ""), "")) for mac in stations}
    try:
        reachable = arp_replies({mac: ip for mac, (ip, _) in clients.items() if ip})
    except OSError:
        reachable = set()
    now = time.monotonic()
    return [dict(mac=mac, ip=ip, name=name,
                 http=now - active.get(ip, -1e9) < 22, arp=mac in reachable)
            for mac, (ip, name) in clients.items()]


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>RK3568 通信检查</title>
<style>
body{margin:0;background:#101923;color:#edf5fb;font:17px system-ui,sans-serif}
main{max-width:420px;margin:12vh auto;padding:25px}
h1{font-size:25px}#state{padding:18px;border-radius:12px;background:#1c3443}
p{line-height:1.6}
</style><main><h1>RK3568 热点</h1><p>本页验证手机与开发板之间的双向通信。</p>
<p id="state" role="status">正在检查…</p><p>可保持本页打开，板端 Qt 会显示检查结果。</p></main>
<script>
async function check() {
  const state = document.querySelector('#state');
  try {
    const response = await fetch('/check', {method:'POST',cache:'no-store',
      signal:AbortSignal.timeout(3000)});
    state.textContent = response.ok ? '手机与开发板通信正常' : '通信检查失败';
  } catch (_) { state.textContent = '暂时无法与开发板通信'; }
}
check(); setInterval(check, 4000);
</script></html>"""


class CheckPage(BaseHTTPRequestHandler):
    def reply(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self.reply(200, PAGE.encode(), "text/html; charset=utf-8")
        else:
            self.send_error(404)

    def do_POST(self):
        if self.path != "/check" or ipaddress.IPv4Address(self.client_address[0]) not in NETWORK:
            self.send_error(404)
            return
        now = time.monotonic()
        try:
            existing = json.loads(HTTP_CLIENTS.read_text())
        except (OSError, ValueError):
            existing = {}
        recent = {ip: stamp for ip, stamp in existing.items() if now - stamp < 22}
        recent[self.client_address[0]] = now
        write_atomic(HTTP_CLIENTS, json.dumps(recent))
        self.reply(200, b"OK", "text/plain")

    def log_message(self, *_args):
        pass


class HotspotServer(HTTPServer):
    def server_bind(self):
        self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, INTERFACE.encode() + b"\0")
        super().server_bind()

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(2)
        return connection, address


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "prepare":
        prepare()
    elif action == "probe":
        print(json.dumps(probe()))
    elif action == "ready":
        raise SystemExit(0 if "state=ENABLED" in control("STATUS").splitlines() else 1)
    elif action == "serve":
        os.umask(0o077)
        HotspotServer((ADDRESS, PORT), CheckPage).serve_forever()
