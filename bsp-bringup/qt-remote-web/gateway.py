"""Authenticated browser gateway shared by the public and LAN entrances."""

from collections import deque
from http.cookies import CookieError, SimpleCookie
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
from pathlib import Path
import secrets
import socket
import ssl
from struct import unpack
import sys
from threading import Lock
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import ProxyHandler, HTTPSHandler, Request, build_opener

BASE = "/rk3568/"
FILES = Path(__file__).resolve().parent
SESSION_TIME = 12 * 3600
COOKIE = "rk3568_session"
MAX_FRAME_SIZE = 512_000


class Gateway(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_args):
        pass

    def start_reply(self, status, mime, length=None, headers=(), chunked=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        if chunked:
            self.send_header("Transfer-Encoding", "chunked")
        elif length is not None:
            self.send_header("Content-Length", str(length))
        else:
            self.send_header("Connection", "close")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; "
            "img-src 'self' blob:; media-src 'self' blob:; connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
        )
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()

    def reply(self, status, data=b"", mime="text/plain; charset=utf-8", headers=()):
        self.start_reply(status, mime, len(data), headers)
        try:
            if data:
                self.wfile.write(data)
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            pass

    def endpoint(self):
        path = urlsplit(self.path).path
        return path[len(BASE):] if path.startswith(BASE) else path.lstrip("/")

    def session(self):
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", ""))
            token = cookie[COOKIE].value
        except (KeyError, CookieError):
            return ""
        with self.server.session_lock:
            return token if self.server.sessions.get(token, 0) > time.monotonic() else ""

    def cookie(self, token, seconds):
        secure = "; Secure" if self.server.secure else ""
        return ("Set-Cookie", f"{COOKIE}={token}; Path={BASE}; Max-Age={seconds}; "
                              f"HttpOnly; SameSite=Strict{secure}")

    def do_GET(self):
        if not self.server.secure and self.headers.get("Host") != self.server.host_header:
            self.reply(403)
            return
        if self.path == BASE.rstrip("/"):
            self.reply(303, headers=(("Location", BASE),))
            return
        route = self.endpoint()
        if route == "":
            self.reply(200, (FILES / "index.html").read_bytes(), "text/html; charset=utf-8")
        elif route == "viewer.js":
            self.reply(200, (FILES / "viewer.js").read_bytes(), "text/javascript; charset=utf-8")
        elif route == "vision.js":
            self.reply(200, (FILES / "vision.js").read_bytes(), "text/javascript; charset=utf-8")
        elif route == "vision":
            self.reply(303, headers=(("Location", BASE + "vision/"),))
        elif route == "vision/":
            if not self.session():
                self.reply(303, headers=(("Location", BASE),))
            else:
                self.reply(200, (FILES / "vision.html").read_bytes(), "text/html; charset=utf-8")
        elif route == "vision/status.json":
            if not self.session():
                self.reply(401)
            else:
                self.proxy_vision_status()
        elif route == "vision/stream.mp4":
            if not self.session():
                self.reply(401)
            else:
                self.proxy_vision_stream()
        elif route.startswith("vision/clips/"):
            if not self.session():
                self.reply(401)
            else:
                self.proxy_vision_clip(route[len("vision/clips/"):])
        elif route in ("session", "frame", "stream"):
            if not self.session():
                self.reply(401)
            elif route == "session":
                self.reply(204)
            elif route == "stream":
                self.stream_frames()
            else:
                self.forward("frame")
        else:
            self.reply(404)

    def do_POST(self):
        if (self.headers.get("Origin") != self.server.origin
                or (not self.server.secure and self.headers.get("Host") != self.server.host_header)):
            self.reply(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 1024:
                raise ValueError()
            self.connection.settimeout(4)
            data = self.rfile.read(size)
        except (ValueError, TimeoutError):
            self.reply(400)
            return
        route = self.endpoint()
        if route == "login":
            self.login(data)
        elif route in ("logout", "pointer", "vision/trigger"):
            token = self.session()
            if not token:
                self.reply(401)
            elif route == "logout":
                with self.server.session_lock:
                    self.server.sessions.pop(token, None)
                self.reply(204, headers=(self.cookie("", 0),))
            elif route == "vision/trigger":
                self.proxy_vision_trigger()
            else:
                self.forward("pointer", data)
        else:
            self.reply(404)

    def login(self, data):
        now = time.monotonic()
        with self.server.session_lock:
            tries = self.server.login_tries
            sessions = self.server.sessions
            while tries and tries[0] <= now - 60:
                tries.popleft()
            if len(tries) >= 12:
                self.reply(429)
                return
            try:
                password = parse_qs(data.decode()).get("password", [""])[0].encode()
            except UnicodeError:
                password = b""
            if not hmac.compare_digest(password, self.server.password):
                tries.append(now)
                self.reply(401)
                return
            for token in [key for key, expiry in sessions.items() if expiry <= now]:
                sessions.pop(token)
            token = secrets.token_urlsafe(32)
            sessions[token] = now + SESSION_TIME
        self.reply(204, headers=(self.cookie(token, SESSION_TIME),))

    def board_request(self, resource, data=None):
        headers = {"Authorization": self.server.bridge, "Content-Type": "application/json"}
        etag = self.headers.get("If-None-Match", "")
        if resource == "frame" and 0 < len(etag) <= 64:
            headers["If-None-Match"] = etag
        return Request(self.server.bridge_url + resource, data, headers=headers)

    def forward(self, resource, data=None):
        try:
            with self.server.bridge_client.open(self.board_request(resource, data), timeout=2.5) as response:
                self.reply(response.status, response.read(MAX_FRAME_SIZE), response.headers["Content-Type"],
                           self.frame_headers(response))
        except HTTPError as error:
            self.reply(error.code, headers=self.frame_headers(error))
        except (URLError, OSError):
            self.reply(503)

    @staticmethod
    def frame_headers(response):
        etag = response.headers.get("ETag")
        return (("ETag", etag),) if etag else ()

    def stream_frames(self):
        try:
            board = self.server.bridge_client.open(self.board_request("stream"), timeout=6)
        except (URLError, OSError):
            self.reply(503)
            return
        try:
            with board:
                self.connection.settimeout(6)
                self.close_connection = True
                self.start_reply(200, "application/octet-stream")
                while self.session():
                    header = board.read(4)
                    if len(header) != 4:
                        return
                    size, = unpack("!I", header)
                    if size > MAX_FRAME_SIZE:
                        return
                    frame = board.read(size)
                    if len(frame) != size or not self.session():
                        return
                    self.wfile.write(header + frame)
                    self.wfile.flush()
        except OSError:
            pass

    def _vision_conn(self, timeout=2.0):
        conn = http.client.HTTPConnection(self.server.vision_host, self.server.vision_port, timeout=timeout)
        conn.connect()
        try:
            conn.sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        except OSError:
            pass
        return conn

    def proxy_vision_status(self):
        conn = None
        try:
            conn = self._vision_conn(timeout=0.9)
            conn.request("GET", "/status.json")
            resp = conn.getresponse()
            body = resp.read(65536)
            self.reply(resp.status, body, "application/json")
        except OSError:
            self.reply(200, b'{"active":false}', "application/json")
        finally:
            if conn:
                conn.close()

    def proxy_vision_trigger(self):
        conn = None
        try:
            conn = self._vision_conn(timeout=2.0)
            conn.request("POST", "/trigger", body=b"", headers={"Content-Length": "0"})
            resp = conn.getresponse()
            body = resp.read(4096)
            self.reply(resp.status, body, "application/json")
        except OSError:
            self.reply(503, b'{"ok":false}', "application/json")
        finally:
            if conn:
                conn.close()

    def proxy_vision_clip(self, name):
        if not name or "/" in name or ".." in name or not name.endswith(".mp4"):
            self.reply(400)
            return
        conn = None
        try:
            conn = self._vision_conn(timeout=5.0)
            conn.request("GET", "/clips/" + name)
            resp = conn.getresponse()
            if resp.status != 200:
                self.reply(resp.status)
                return
            length = resp.getheader("Content-Length")
            self.start_reply(
                200,
                "video/mp4",
                int(length) if length and length.isdigit() else None,
                headers=(("Content-Disposition", f'inline; filename="{name}"'),),
            )
            while True:
                chunk = resp.read(32768)
                if not chunk:
                    break
                self.wfile.write(chunk)
            self.wfile.flush()
        except OSError:
            pass
        finally:
            if conn:
                conn.close()

    def proxy_vision_stream(self):
        conn = None
        try:
            conn = self._vision_conn(timeout=5.0)
            conn.request("GET", "/stream.mp4")
            resp = conn.getresponse()
            if resp.status != 200:
                self.reply(resp.status)
                return
            try:
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
            self.connection.settimeout(6)
            self.close_connection = True
            self.start_reply(200, "video/mp4", chunked=True)
            while self.session():
                # read1 returns as soon as any chunk arrives from MPP encoder (zero buffering)
                data = resp.read1(16384)
                if not data:
                    break
                self.wfile.write(f"{len(data):x}\r\n".encode("ascii") + data + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except OSError:
            pass
        finally:
            if conn:
                conn.close()


def make_server(address, origin, password, bridge_url, bridge_token, ssl_context=None):
    server = ThreadingHTTPServer(address, Gateway)
    parsed_origin = urlsplit(origin)
    parsed_bridge = urlsplit(bridge_url)
    server.origin = origin
    server.host_header = parsed_origin.netloc
    server.secure = parsed_origin.scheme == "https"
    server.password = password
    server.bridge_url = bridge_url
    server.vision_host = parsed_bridge.hostname or "127.0.0.1"
    server.vision_port = 8555
    server.bridge = "Bearer " + bridge_token
    server.bridge_client = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl_context))
    server.sessions = {}
    server.login_tries = deque()
    server.session_lock = Lock()
    return server


def main():
    config = Path(sys.argv[1])
    ssl_context = ssl.create_default_context(cafile=str(config / "board.crt"))
    with make_server(
        ("127.0.0.1", 18770), (config / "url").read_text().strip().split(BASE, 1)[0],
        (config / "password").read_bytes().strip(), "https://172.27.64.2:8749/",
        (config / "bridge-token").read_text().strip(), ssl_context,
    ) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
