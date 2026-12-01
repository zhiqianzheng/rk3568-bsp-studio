#!/usr/bin/env python3
"""Qt Quick launcher for the RK3568 touchscreen."""
import glob
import os
from pathlib import Path
import signal
import sys
import time

from PyQt5.QtCore import QObject, QProcess, QRectF, QSettings, Qt, QTimer, QUrl, pyqtProperty, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QImage
from PyQt5.QtQml import QQmlApplicationEngine, qmlRegisterType
from PyQt5.QtQuick import QQuickPaintedItem
from PyQt5.QtWidgets import QApplication

from bench_work import Workshop
from desktop_controls import DesktopControls
from ai_panel import AiRunner
from vision_pipeline import VisionPipeline, VisionShmPreview
from watch_panel import WatchPanel
from ambient_sensor import AmbientSensor
from voice_controls import VoiceControls
from voice_board import BoardReader
from announcements import Announcements
from board_info import BoardInfo
from bluetooth_settings import BluetoothSettings
from hdmi_mirror import HdmiMirror
from servo_color import ServoColor
from wifi_settings import WifiSettings
from hotspot_settings import HotspotSettings
from network_time import NetworkTime
from network_status import NetworkStatus
from remote_desktop import RemoteDesktop
from fc_game import GameView
from expansion_status import ExpansionStatus
from infrared_remote import InfraredRemote
from lx_view import LxView
from ota_panel import OtaPanel
from wallpaper import Wallpapers
from image_studio import ImageStudio, ImageDictation
from audio_output import AudioOutput
from weather import Weather
from header_peripherals import FingerprintSensor, GnssReceiver, HallSensor, NfcReader, RgbStrip, UltrasonicSensor
from imu_printer import MotionSensor, UsbPrinter
from codex_voice import CodexVoice

APP_DIR = Path(__file__).resolve().parent
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
FRAME_SIZE = FRAME_WIDTH * FRAME_HEIGHT * 4


class BenchClock(QObject):
    @pyqtSlot(result=float)
    def milliseconds(self):
        return time.monotonic_ns() / 1_000_000


class ScreenSettings(QObject):
    brightnessChanged = pyqtSignal()
    orientationChanged = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.device = next(iter(sorted(Path("/sys/class/backlight").glob("*"))), None)
        self.preferences = QSettings("rk3568", "panel-display")
        self.inverted = self.preferences.value("inverted", False, type=bool)
        self.level = self.read_level("brightness")
        self.maximum = self.read_level("max_brightness")

    @pyqtProperty(bool, notify=orientationChanged)
    def panelInverted(self):
        return self.inverted

    @pyqtSlot()
    def flipPanel(self):
        self.inverted = not self.inverted
        self.preferences.setValue("inverted", self.inverted)
        self.preferences.sync()
        self.orientationChanged.emit()

    def read_level(self, attribute):
        if self.device:
            try:
                return int((self.device / attribute).read_text())
            except (OSError, ValueError):
                pass
        return 0

    @pyqtProperty(int, notify=brightnessChanged)
    def brightness(self):
        return self.level

    @pyqtProperty(int, constant=True)
    def maxBrightness(self):
        return self.maximum

    @pyqtSlot(int)
    def changeBrightness(self, delta):
        if not self.maximum:
            return
        level = max(1, min(self.maximum, self.level + delta))
        try:
            (self.device / "brightness").write_text(f"{level}\n")
        except OSError as error:
            print(f"Could not change backlight: {error}", file=sys.stderr)
            return
        self.level = self.read_level("brightness")
        self.brightnessChanged.emit()


class CameraPreview(QQuickPaintedItem):
    statusChanged = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.fit_image = False
        self.image = QImage()
        self.pending = bytearray()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ForwardedErrorChannel)
        self.process.readyReadStandardOutput.connect(self.read_frames)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)
        self.active = False

    @pyqtProperty(bool)
    def fit(self):
        return self.fit_image

    @fit.setter
    def fit(self, value):
        self.fit_image = value
        self.update()

    @pyqtSlot()
    def start(self):
        if self.process.state() != QProcess.NotRunning:
            return
        for name in sorted(glob.glob("/sys/class/video4linux/video*/name")):
            node = Path(name)
            if node.read_text().strip() == "rkisp_mainpath":
                self.pending.clear()
                self.image = QImage()
                self.active = True
                self.statusChanged.emit("Starting camera…")
                arguments = ["/dev/" + node.parent.name, "-"]
                sensors = [
                    path.parent.name
                    for path in Path("/sys/class/video4linux").glob("v4l-subdev*/name")
                    if "ov8858" in path.read_text().lower()
                ]
                if len(sensors) == 1 and os.getenv("QT_LAUNCHER_CAMERA_AIQ") != "1":
                    arguments.append("/dev/" + sensors[0])
                self.process.start(str(APP_DIR / "camera-frames"), arguments)
                return
        self.statusChanged.emit("Camera unavailable")

    @pyqtSlot()
    def stop(self):
        self.active = False
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
        self.pending.clear()
        self.image = QImage()
        self.update()

    def shutdown(self):
        self.stop()
        self.process.waitForFinished(1000)

    def read_frames(self):
        data = bytes(self.process.readAllStandardOutput())
        if not self.active:
            return
        self.pending.extend(data)
        count = len(self.pending) // FRAME_SIZE
        if count:
            end = count * FRAME_SIZE
            frame = bytes(self.pending[end - FRAME_SIZE:end])
            del self.pending[:end]
            if self.image.isNull():
                self.statusChanged.emit("")
                print("Qt camera preview received its first frame", flush=True)
            self.image = QImage(frame, FRAME_WIDTH, FRAME_HEIGHT,
                                QImage.Format_RGB32).copy()
            self.update()

    def finished(self, _code, _status):
        if self.active:
            self.statusChanged.emit("Camera stream stopped. Tap Retry.")

    def failed(self, _error):
        if self.active and self.process.state() == QProcess.NotRunning:
            self.statusChanged.emit("Camera could not start. Tap Retry.")

    def paint(self, painter):
        if not self.image.isNull():
            scale_for = min if self.fit_image else max
            scale = scale_for(self.width() / FRAME_WIDTH, self.height() / FRAME_HEIGHT)
            width, height = FRAME_WIDTH * scale, FRAME_HEIGHT * scale
            painter.drawImage(QRectF((self.width() - width) / 2,
                                     (self.height() - height) / 2,
                                     width, height), self.image)


class MusicPlayer(QObject):
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.tracks = [
            ("Daisy Bell", "daisy-bell.wav"),
            ("Alexander's Ragtime Band", "ragtime.wav"),
            ("Evening Arpeggios", "audio-melody.wav"),
        ]
        self.message = "Select a track"
        self.testing_speaker = False
        self.process = QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.failed)

    @pyqtProperty("QStringList", constant=True)
    def titles(self):
        return [title for title, _ in self.tracks]

    @pyqtProperty(str, notify=changed)
    def status(self):
        return self.message

    def play_file(self, filename):
        self.process.start("/bin/sh", [str(APP_DIR / "play-music"), str(filename)])

    def show_status(self, message):
        self.message = message
        self.changed.emit()

    @pyqtSlot(int)
    def play(self, index):
        if not 0 <= index < len(self.tracks):
            return
        self.stop()
        title, filename = self.tracks[index]
        self.show_status("Playing: " + title)
        self.play_file(APP_DIR / "music" / filename)

    @pyqtSlot()
    def test_speaker(self):
        self.stop()
        self.testing_speaker = True
        self.show_status("正在播放测试音")
        self.play_file(APP_DIR / "speaker-test.wav")

    @pyqtSlot()
    def stop_speaker_test(self):
        if self.testing_speaker:
            self.stop()

    @pyqtSlot()
    def stop(self):
        self.testing_speaker = False
        if self.process.state() != QProcess.NotRunning:
            self.process.kill()
            self.process.waitForFinished(500)
        self.show_status("Select a track")

    def finished(self, code, _status):
        speaker_test = self.testing_speaker
        self.testing_speaker = False
        if code:
            error = bytes(self.process.readAllStandardError()).decode(errors="replace").strip()
            self.show_status(error.splitlines()[-1] if error else "Playback failed")
        else:
            self.show_status("测试音播放完成" if speaker_test else "Playback finished")

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.show_status("Could not start player")



def configure_keyboard():
    if "QT_QPA_EVDEV_KEYBOARD_PARAMETERS" in os.environ:
        return
    devices = []
    for event in sorted(Path("/sys/class/input").glob("event*")):
        try:
            keys = int((event / "device/capabilities/key").read_text().split()[-1], 16)
        except (OSError, ValueError, IndexError):
            continue
        path = Path("/dev/input") / event.name
        if path.exists() and all(keys & (1 << key) for key in (28, 44, 57)):
            devices.append(str(path))
    if devices:
        os.environ["QT_QPA_EVDEV_KEYBOARD_PARAMETERS"] = ":".join(devices)


def main():
    os.environ.setdefault("QT_IM_MODULE", "qtvirtualkeyboard")
    configure_keyboard()
    QApplication.setAttribute(Qt.AA_UseSoftwareOpenGL)
    smoke = "--smoke" in sys.argv
    app = QApplication([arg for arg in sys.argv if arg != "--smoke"])
    # Keep Python processing signals while Qt is in its native event loop.
    signal.signal(signal.SIGTERM, lambda _signal, _frame: app.quit())
    signal_timer = QTimer(app)
    signal_timer.timeout.connect(lambda: None)
    signal_timer.start(200)
    qmlRegisterType(CameraPreview, "Board", 1, 0, "CameraPreview")
    qmlRegisterType(VisionShmPreview, "Board", 1, 0, "VisionShmPreview")
    qmlRegisterType(LxView, "Board", 1, 0, "LxView")
    qmlRegisterType(GameView, "Board", 1, 0, "GameView")
    engine = QQmlApplicationEngine()
    audio_output = AudioOutput(app)
    engine.rootContext().setContextProperty("audioOutput", audio_output)
    workshop = Workshop()
    engine.rootContext().setContextProperty("workshop", workshop)
    bench_clock = BenchClock(app)
    engine.rootContext().setContextProperty("benchClock", bench_clock)
    time_sync = NetworkTime(app)
    engine.rootContext().setContextProperty("networkTime", time_sync)
    ota = OtaPanel()
    engine.rootContext().setContextProperty("otaPanel", ota)
    wallpapers = Wallpapers()
    engine.rootContext().setContextProperty("wallpapers", wallpapers)
    settings = ScreenSettings()
    music = MusicPlayer()
    codex_voice = CodexVoice(music.stop, app)
    codex_voice.headphone_inserted = lambda: audio_output.inserted
    image_studio = ImageStudio(wallpapers, app)
    image_dictation = ImageDictation(music.stop, app)
    engine.rootContext().setContextProperty("imageStudio", image_studio)
    engine.rootContext().setContextProperty("imageDictation", image_dictation)
    app.aboutToQuit.connect(image_studio.shutdown)
    app.aboutToQuit.connect(image_dictation.shutdown)
    servo_color = ServoColor()
    watch_panel = WatchPanel()
    engine.rootContext().setContextProperty("environmentWatch", watch_panel)
    ambient_sensor = AmbientSensor()
    ai_runner = AiRunner()
    board_info = BoardInfo()
    expansion = ExpansionStatus()
    engine.rootContext().setContextProperty("expansionStatus", expansion)
    infrared = InfraredRemote(app)
    engine.rootContext().setContextProperty("infraredRemote", infrared)
    app.aboutToQuit.connect(infrared.close)
    wifi_settings = WifiSettings()
    hotspot_settings = HotspotSettings()
    network_status = NetworkStatus(app)
    remote_desktop = RemoteDesktop(app, network_status)
    fingerprint = FingerprintSensor()
    gnss = GnssReceiver()
    weather = Weather(gnss)
    hall = HallSensor()
    ultrasonic = UltrasonicSensor()
    nfc = NfcReader()
    rgb = RgbStrip()
    motion = MotionSensor()
    printer = UsbPrinter(image_studio)
    announcements = Announcements(ambient_sensor, servo_color, motion, hall, gnss, ultrasonic,
                                  fingerprint, nfc, rgb, printer, audio_output, network_status,
                                  lambda: engine.rootObjects()[0].property("page"), app)
    fingerprint.matched.connect(announcements.fingerprint_matched)
    nfc.notification.connect(announcements.card)
    infrared.keyPressed.connect(announcements.infrared_key)
    infrared.speechDisabled.connect(announcements.stop_infrared)
    infrared.set_page_open(False)
    engine.rootContext().setContextProperty("announcements", announcements)
    app.aboutToQuit.connect(announcements.shutdown)
    bluetooth_settings = BluetoothSettings()
    codex_voice.board_reader = BoardReader(board_info, announcements, expansion, settings, bluetooth_settings, weather)
    app.aboutToQuit.connect(music.stop)
    app.aboutToQuit.connect(codex_voice.shutdown)
    app.aboutToQuit.connect(servo_color.close_page)
    app.aboutToQuit.connect(ai_runner.shutdown)
    vision_pipeline = VisionPipeline()
    app.aboutToQuit.connect(vision_pipeline.shutdown)
    app.aboutToQuit.connect(wifi_settings.shutdown)
    app.aboutToQuit.connect(hotspot_settings.shutdown)
    app.aboutToQuit.connect(remote_desktop.close)
    app.aboutToQuit.connect(fingerprint.stop)
    app.aboutToQuit.connect(gnss.close)
    app.aboutToQuit.connect(hall.close)
    app.aboutToQuit.connect(nfc.cancel.set)
    app.aboutToQuit.connect(lambda: motion.set_active(False))
    app.aboutToQuit.connect(bluetooth_settings.shutdown)
    engine.rootContext().setContextProperty("musicPlayer", music)
    engine.rootContext().setContextProperty("boardAdmin", codex_voice.local_command)
    engine.rootContext().setContextProperty("codexVoice", codex_voice)
    engine.rootContext().setContextProperty("screenSettings", settings)
    engine.rootContext().setContextProperty("servoColor", servo_color)
    engine.rootContext().setContextProperty("ambientSensor", ambient_sensor)
    engine.rootContext().setContextProperty("aiRunner", ai_runner)
    engine.rootContext().setContextProperty("visionPipeline", vision_pipeline)
    engine.rootContext().setContextProperty("boardInfo", board_info)
    engine.rootContext().setContextProperty("wifiSettings", wifi_settings)
    engine.rootContext().setContextProperty("hotspotSettings", hotspot_settings)
    engine.rootContext().setContextProperty("networkStatus", network_status)
    engine.rootContext().setContextProperty("remoteDesktop", remote_desktop)
    engine.rootContext().setContextProperty("fingerprintSensor", fingerprint)
    engine.rootContext().setContextProperty("gnssReceiver", gnss)
    engine.rootContext().setContextProperty("weatherPanel", weather)
    engine.rootContext().setContextProperty("hallSensor", hall)
    engine.rootContext().setContextProperty("ultrasonicSensor", ultrasonic)
    engine.rootContext().setContextProperty("nfcReader", nfc)
    engine.rootContext().setContextProperty("rgbStrip", rgb)
    engine.rootContext().setContextProperty("motionSensor", motion)
    engine.rootContext().setContextProperty("usbPrinter", printer)
    engine.rootContext().setContextProperty("bluetoothSettings", bluetooth_settings)
    start_camera = os.getenv("QT_LAUNCHER_START_CAMERA") == "1"
    engine.rootContext().setContextProperty("startCamera", start_camera)
    controls = DesktopControls(music, codex_voice, ai_runner, image_studio, announcements, app)
    engine.rootContext().setContextProperty("desktopControls", controls)
    engine.load(QUrl.fromLocalFile(str(APP_DIR / "Home.qml")))
    if not engine.rootObjects():
        return 1
    nfc.start()
    window = engine.rootObjects()[0]
    remote_desktop.attach(window, servo_color.stop_servo)
    for name in ("cameraItem", "aiCameraItem"):
        app.aboutToQuit.connect(window.property(name).shutdown)
    music_view = window.property("musicItem")
    codex_voice.board_controls = VoiceControls(wallpapers, servo_color, rgb, audio_output, music_view)
    for page, player in ((24, music_view), (27, window.property("videoItem"))):
        controls.add_player(page, player)
        app.aboutToQuit.connect(player.stop)
    app.aboutToQuit.connect(window.property("gameItem").stop)
    mirror = HdmiMirror()
    mirror_timer = QTimer(app)
    mirror_timer.timeout.connect(mirror.update)
    mirror_timer.start(1000)
    app.aboutToQuit.connect(mirror.close)
    if os.getenv("QT_OTA_READY"):
        QTimer.singleShot(2500, lambda: Path(os.environ["QT_OTA_READY"]).touch())
    print("Qt launcher ready", flush=True)
    if smoke:
        QTimer.singleShot(4000 if start_camera else 400, app.quit)
    exit_code = app.exec_()
    del engine
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
