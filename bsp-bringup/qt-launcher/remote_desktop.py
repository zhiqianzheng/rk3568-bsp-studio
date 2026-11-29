"""Read the Qt window and apply authorized pointer events from the local gateway."""

from base64 import b64encode
from functools import cached_property
from hashlib import blake2s
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
import math
from pathlib import Path
from queue import Empty, Queue
import secrets
import ssl
from socketserver import TCPServer
from struct import pack
import subprocess
from threading import BoundedSemaphore, Lock, Thread
import time

from PyQt5.QtCore import QByteArray, QBuffer, QEvent, QIODevice, QObject, QPoint, QPointF, Qt, QTimer, pyqtProperty, pyqtSignal
from PyQt5.QtGui import QColor, QGuiApplication, QImage, QMouseEvent, QPainter, QWheelEvent

from remote_web.gateway import BASE, make_server

CONFIG = Path("/etc/rk3568-remote")
ADDRESS = "172.27.64.2"
PORT = 8749
FRAME_INTERVAL = 1 / 12
STREAM_DURATION = 25
LAN_PORT = 8780


class AddressHttpServer(ThreadingHTTPServer):
    def server_bind(self):
        # HTTPServer normally calls getfqdn() here. Both board listeners use
        # numeric addresses and never need a PTR lookup.
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


class RemoteHttpServer(AddressHttpServer):
    daemon_threads = True

    def get_request(self):
        connection, address = super().get_request()
        connection.settimeout(3)
        try:
            return self.tls.wrap_socket(connection, server_side=True), address
        except OSError:
            connection.close()
            raise


class Handler(BaseHTTPRequestHandler):
    def reply(self, code, payload=b"", mime="text/plain", etag=""):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(payload)

    def authorized(self):
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.server.token):
            self.reply(403)
            return False
        return True

    def request_qt(self, action, value=None):
        result = Queue(maxsize=1)
        self.server.desktop.request.emit(action, (time.monotonic() + 1.5, value), result)
        try:
            return result.get(timeout=1.5)
        except Empty:
            return 503, b""

    def do_GET(self):
        if self.authorized():
            if self.path == "/frame":
                status, frame = self.server.desktop.capture(self)
                etag = '"' + blake2s(frame, digest_size=16).hexdigest() + '"' if status == 200 else ""
                if etag and self.headers.get("If-None-Match") == etag:
                    status, frame = 304, b""
                self.reply(status, frame, "image/jpeg", etag)
            elif self.path == "/stream":
                self.stream_frames()
            else:
                self.reply(404)

    def stream_frames(self):
        desktop = self.server.desktop
        if not desktop.stream_slots.acquire(blocking=False):
            self.reply(503)
            return
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            previous = None
            last_sent = float("-inf")
            deadline = time.monotonic() + STREAM_DURATION
            while time.monotonic() < deadline:
                started = time.monotonic()
                status, frame = desktop.capture(self)
                if status == 200 and frame != previous:
                    self.wfile.write(pack("!I", len(frame)) + frame)
                    previous, last_sent = frame, started
                elif started - last_sent >= 2:
                    self.wfile.write(pack("!I", 0))
                    last_sent = started
                time.sleep(max(0, FRAME_INTERVAL - (time.monotonic() - started)))
        except OSError:
            pass
        finally:
            desktop.stream_slots.release()

    def do_POST(self):
        if not self.authorized():
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.path != "/pointer" or not 1 <= size <= 1024:
                raise ValueError()
            value = json.loads(self.rfile.read(size))
            event, x, y, viewer = (value[key] for key in ("event", "x", "y", "viewer"))
            if (event not in ("down", "up", "move", "hold", "cancel", "wheel")
                    or type(x) not in (int, float) or type(y) not in (int, float)
                    or not (math.isfinite(x) and math.isfinite(y) and 0 <= x <= 1 and 0 <= y <= 1)
                    or not isinstance(viewer, str) or len(viewer) != 32):
                raise ValueError()
            parameters = (event, x, y, viewer)
            if event == "wheel":
                dx, dy = value["dx"], value["dy"]
                if not all(type(delta) is int and abs(delta) <= 2048 for delta in (dx, dy)):
                    raise ValueError()
                parameters += (dx, dy)
        except (KeyError, TypeError, ValueError):
            self.reply(400)
            return
        code, reply = self.request_qt("pointer", parameters)
        self.reply(code, reply)

    def log_message(self, *_args):
        pass


class RemoteDesktop(QObject):
    request = pyqtSignal(str, object, object)
    lanChanged = pyqtSignal()
    lanReady = pyqtSignal(str, str, bool)

    def __init__(self, app, network):
        super().__init__(app)
        self.window = None
        self.owner = ""
        self.point = QPointF()
        self.stop_motion = None
        self.frame = b""
        self.frame_at = float("-inf")
        self.frame_lock = Lock()
        self.stream_slots = BoundedSemaphore(3)
        self.server = None
        self.network = network
        self.lan_bridge = None
        self.lan_jobs = Queue()
        self.lan_target = ""
        self.lanReady.connect(self.apply_lan, Qt.QueuedConnection)
        self.lan_token = secrets.token_urlsafe(32)
        self._lan_url = ""
        self._lan_qr = ""
        self._lan_network = ""
        self.web_pointer = False
        self.request.connect(self.process_request, Qt.QueuedConnection)
        self.pointer_timeout = QTimer(self, interval=1200, singleShot=True)
        self.pointer_timeout.timeout.connect(self.cancel_pointer)
        self.start_retry = QTimer(self, interval=1800)
        self.start_retry.timeout.connect(self.start_server)

    @pyqtProperty(str, constant=True)
    def url(self):
        return self.read_setting("url")

    @cached_property
    def _access_qr(self):
        return self.make_qr(self.url)

    @staticmethod
    def make_qr(url):
        if not url:
            return ""
        try:
            png = subprocess.run(
                ["/usr/bin/qrencode", "-t", "PNG", "-s", "6", "-m", "4",
                 "-l", "M", "-o", "-", "--", url],
                capture_output=True, check=True, timeout=2,
            ).stdout
        except (OSError, subprocess.SubprocessError) as error:
            print(f"Remote access QR unavailable ({type(error).__name__})", flush=True)
            return ""
        return "data:image/png;base64," + b64encode(png).decode("ascii")

    @pyqtProperty(str, constant=True)
    def accessQr(self):
        return self._access_qr

    @pyqtProperty("QVariantMap", notify=lanChanged)
    def lan(self):
        return dict(url=self._lan_url, qr=self._lan_qr, network=self._lan_network)

    @pyqtProperty(str, constant=True)
    def lanPassword(self):
        return self.read_setting("lan-password")

    @pyqtProperty(bool)
    def webPointer(self):
        return self.web_pointer

    @pyqtProperty(str, constant=True)
    def password(self):
        return self.read_setting("password")

    @staticmethod
    def read_setting(name):
        try:
            return (CONFIG / name).read_text().strip()
        except OSError:
            return ""

    def attach(self, window, stop_motion):
        self.window = window
        self.stop_motion = stop_motion
        if self.url and self.password:
            self.start_retry.start()
            self.start_server()
        if self.lanPassword:
            try:
                self.lan_bridge = AddressHttpServer(("127.0.0.1", 0), Handler)
            except OSError as error:
                print(f"Qt LAN loopback: {error}", flush=True)
                return
            self.lan_bridge.desktop = self
            self.lan_bridge.token = ("Bearer " + self.lan_token).encode()
            self.serve(self.lan_bridge)
            Thread(target=self.lan_worker, args=(self.lanPassword.encode(), self.lan_bridge.server_port),
                   daemon=True).start()
            self.network.changed.connect(self.update_lan)
            self.update_lan()

    @staticmethod
    def serve(server):
        Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    @staticmethod
    def stop_server(server):
        if server:
            server.shutdown()
            server.server_close()

    def update_lan(self):
        address = self.network.lan_ip
        if address != self.lan_target:
            self.lan_target = address
            self._lan_url = self._lan_qr = ""
            self.lan_jobs.put(address)
        self._lan_network = self.network.lan_network if self._lan_url else ""
        self.lanChanged.emit()

    def lan_worker(self, password, bridge_port):
        server = None
        while True:
            address = self.lan_jobs.get()
            self.stop_server(server)
            server = None
            # DHCP/AP changes can arrive while a listener is being prepared.
            while address is not None:
                try:
                    address = self.lan_jobs.get_nowait()
                except Empty:
                    break
            if address is None:
                return
            if not address:
                continue
            origin = f"http://{address}:{LAN_PORT}"
            try:
                server = make_server((address, LAN_PORT), origin, password,
                                     f"http://127.0.0.1:{bridge_port}/", self.lan_token)
            except OSError as error:
                print(f"Qt LAN remote access: {error}", flush=True)
                self.lanReady.emit(address, "", False)
                continue
            self.serve(server)
            self.lanReady.emit(address, self.make_qr(origin + BASE), True)

    def apply_lan(self, address, qr, ready):
        if address != self.lan_target:
            return
        if not ready:
            self.lan_target = ""
            if self.lan_bridge:
                QTimer.singleShot(2000, self.retry_lan)
            return
        self._lan_url = f"http://{address}:{LAN_PORT}" + BASE
        self._lan_qr = qr
        self._lan_network = self.network.lan_network
        self.lanChanged.emit()

    def retry_lan(self):
        if self.lan_bridge:
            self.update_lan()

    def start_server(self):
        token = self.read_setting("bridge-token")
        if not token:
            return
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.load_cert_chain(CONFIG / "board.crt", CONFIG / "board.key")
            self.server = RemoteHttpServer((ADDRESS, PORT), Handler)
        except OSError:
            return
        self.server.tls = context
        self.server.desktop = self
        self.server.token = ("Bearer " + token).encode()
        self.start_retry.stop()
        self.serve(self.server)
        print("Qt remote desktop ready", flush=True)

    def process_request(self, action, job, result):
        deadline, value = job
        if time.monotonic() > deadline:
            result.put((503, b""))
            return
        try:
            if action == "frame":
                if self.window.property("remotePrivate"):
                    payload = self.private_frame()
                else:
                    payload = self.window.grabWindow()
                    if self.window.property("inverted"):
                        payload = payload.mirrored(True, True)
                code = 503 if payload.isNull() else 200
            else:
                code, payload = self.pointer(*value), b""
        except (RuntimeError, ValueError) as error:
            print(f"Qt remote desktop: {error}", flush=True)
            code, payload = 503, b""
        result.put((code, payload))

    def private_frame(self):
        image = QImage(self.window.width(), self.window.height(), QImage.Format_RGB32)
        image.fill(QColor("#101923"))
        painter = QPainter(image)
        painter.setPen(QColor("#d9ebf5"))
        font = painter.font()
        font.setPixelSize(25)
        painter.setFont(font)
        message = ("Terminal is available on the board screen only."
                   if self.window.property("page") == 20 else "Available on the board screen only.")
        painter.drawText(image.rect(), Qt.AlignCenter, message)
        painter.end()
        return image

    def capture(self, handler):
        with self.frame_lock:
            now = time.monotonic()
            if now - self.frame_at >= FRAME_INTERVAL:
                status, image = handler.request_qt("frame")
                if status != 200:
                    return 503, b""
                self.frame_at = now
                data = QByteArray()
                buffer = QBuffer(data)
                buffer.open(QIODevice.WriteOnly)
                if image.save(buffer, "JPEG", 70):
                    self.frame = bytes(data)
            return (200, self.frame) if self.frame else (503, b"")

    def mouse(self, event, point, button, buttons):
        global_point = QPointF(self.window.mapToGlobal(point.toPoint()))
        message = QMouseEvent(event, point, global_point, button, buttons, Qt.NoModifier)
        self.web_pointer = True
        try:
            QGuiApplication.sendEvent(self.window, message)
        finally:
            self.web_pointer = False

    def pointer(self, event, x, y, viewer, dx=0, dy=0):
        if self.window.property("remotePrivate"):
            self.cancel_pointer()
            return 403
        # Browser frames are upright regardless of how the panel is mounted.
        if self.window.property("inverted"):
            x, y = 1 - x, 1 - y
        point = QPointF(x * (self.window.width() - 1), y * (self.window.height() - 1))
        if event == "wheel":
            if self.owner:
                return 409
            self.scroll(point, dx, dy)
            return 204
        if event == "down":
            if self.owner:
                return 409
            self.owner = viewer
            self.point = point
            self.mouse(QEvent.MouseButtonPress, point, Qt.LeftButton, Qt.LeftButton)
        elif self.owner != viewer:
            return 409
        elif event == "cancel":
            self.cancel_pointer()
            return 204
        elif event == "move":
            self.point = point
            self.mouse(QEvent.MouseMove, point, Qt.NoButton, Qt.LeftButton)
        elif event == "up":
            self.owner = ""
            self.pointer_timeout.stop()
            self.mouse(QEvent.MouseButtonRelease, point, Qt.LeftButton, Qt.NoButton)
            return 204
        self.pointer_timeout.start()
        return 204

    def scroll(self, point, dx, dy):
        global_point = QPointF(self.window.mapToGlobal(point.toPoint()))
        # Qt deltas point in the opposite direction to browser scroll offsets.
        delta = QPoint(-dx, -dy)
        message = QWheelEvent(point, global_point, delta, delta, Qt.NoButton,
                              Qt.NoModifier, Qt.NoScrollPhase, False)
        QGuiApplication.sendEvent(self.window, message)

    def cancel_pointer(self):
        if self.owner:
            self.owner = ""
            # Release outside the target so a lost link cannot complete a button click.
            self.mouse(QEvent.MouseMove, QPointF(-1, -1), Qt.NoButton, Qt.LeftButton)
            self.mouse(QEvent.MouseButtonRelease, QPointF(-1, -1), Qt.LeftButton, Qt.NoButton)
            self.stop_motion()

    def close(self):
        self.start_retry.stop()
        self.pointer_timeout.stop()
        self.cancel_pointer()
        self.lan_target = ""
        self.lan_jobs.put(None)
        self.stop_server(self.lan_bridge)
        self.lan_bridge = None
        self.stop_server(self.server)
