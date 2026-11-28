"""Read the DHT11 IIO channels without blocking the touchscreen."""
from pathlib import Path
from threading import Thread
from time import monotonic

from PyQt5.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot


DHT11_DEVICE = Path("/sys/bus/platform/devices/ambient-sensor")


class AmbientSensor(QObject):
    changed = pyqtSignal()
    read_finished = pyqtSignal(object, str)

    def __init__(self):
        super().__init__()
        self.values = {}
        self.status = "Waiting for DHT11 data"
        self.pending = False
        self.last_poll = None
        self.read_finished.connect(self.update_sample)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return {"values": self.values, "status": self.status}

    @pyqtSlot()
    def refresh(self):
        now = monotonic()
        if self.pending or (self.last_poll is not None and now - self.last_poll < 2.5):
            return
        self.pending = True
        self.last_poll = now
        Thread(target=self.read_channels, daemon=True).start()

    def read_channels(self):
        device = next(DHT11_DEVICE.glob("iio:device*"), None)
        if device is None:
            self.read_finished.emit({}, "DHT11 driver unavailable")
            return
        try:
            temperature = int((device / "in_temp_input").read_text()) / 1000
            humidity = int((device / "in_humidityrelative_input").read_text()) / 1000
        except (OSError, ValueError):
            self.read_finished.emit({}, "DHT11 not responding · retrying")
        else:
            self.read_finished.emit({"temperature": temperature, "humidity": humidity}, "Live")

    @pyqtSlot(object, str)
    def update_sample(self, values, status):
        self.values = values
        self.status = status
        self.pending = False
        self.changed.emit()
