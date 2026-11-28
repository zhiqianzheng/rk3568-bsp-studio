"""Control the J14 servo and TCS3472 module from the Qt launcher."""

from pathlib import Path
from threading import Lock, Thread, Timer, current_thread
from time import sleep

from PyQt5.QtCore import QObject, pyqtProperty, pyqtSignal, pyqtSlot


COLOR_ADDRESS = "3-0029"
COLOR_DEVICE = Path("/sys/bus/i2c/devices") / COLOR_ADDRESS
COLOR_DRIVER = Path("/sys/bus/i2c/drivers/tcs3472")
COLOR_CHANNELS = ("red", "green", "blue", "clear")


class ServoColor(QObject):
    changed = pyqtSignal()
    color_read = pyqtSignal(object, str)

    def __init__(self):
        super().__init__()
        self.pwm = None
        self.led = None
        self.servo_on = False
        self.servo_lock = Lock()
        self.stop_timer = None
        self.led_on = False
        self.servo_status = "PWM off"
        self.light_status = "Waiting for sensor"
        self.sample = {}
        self.sample_number = 0
        self.color_pending = False
        self.color_needs_rebind = False
        self.color_read.connect(self.update_color)

    @pyqtProperty("QVariantMap", notify=changed)
    def state(self):
        return {
            "servoOn": self.servo_on, "ledOn": self.led_on,
            "servoStatus": self.servo_status, "lightStatus": self.light_status,
            "sample": self.sample, "sampleNumber": self.sample_number,
        }

    def pwm_channel(self):
        if self.pwm is None:
            for chip in Path("/sys/class/pwm").glob("pwmchip*"):
                if (chip / "device").resolve().name == "fe6f0020.pwm":
                    channel = chip / "pwm0"
                    if not channel.exists():
                        (chip / "export").write_text("0")
                    self.pwm = channel
                    break
            else:
                raise OSError("PWM10 unavailable")
        return self.pwm

    @pyqtSlot(int)
    def jog(self, direction):
        self.start_turn(direction, 0.30)

    @pyqtSlot(int)
    def hold(self, direction):
        self.start_turn(direction, 0.45)

    def start_turn(self, direction, timeout):
        pulse_ns = 1_400_000 if direction < 0 else 1_600_000
        with self.servo_lock:
            if self.servo_on:
                return
            try:
                pwm = self.pwm_channel()
                if (pwm / "enable").read_text().strip() == "1":
                    (pwm / "enable").write_text("0")
                if int((pwm / "duty_cycle").read_text()) > 20_000_000:
                    (pwm / "duty_cycle").write_text("0")
                (pwm / "period").write_text("20000000")
                (pwm / "polarity").write_text("normal")
                (pwm / "duty_cycle").write_text(str(pulse_ns))
                (pwm / "enable").write_text("1")
                self.servo_on = True
                self.servo_status = "Turning"
                # 舵机的停止时限独立于 Qt 事件循环。
                self.arm_stop_timer(timeout)
            except OSError as error:
                self.servo_status = str(error)
        self.changed.emit()

    def arm_stop_timer(self, timeout):
        if self.stop_timer is not None:
            self.stop_timer.cancel()
        self.stop_timer = Timer(timeout, self.finish_turn)
        self.stop_timer.start()

    @pyqtSlot()
    def renew_hold(self):
        with self.servo_lock:
            if self.servo_on:
                self.arm_stop_timer(0.45)

    def finish_turn(self):
        self.disable_servo(current_thread())

    @pyqtSlot()
    def stop_servo(self):
        self.disable_servo()

    def disable_servo(self, timer=None):
        with self.servo_lock:
            if timer is not None and self.stop_timer is not timer:
                return
            if self.stop_timer is not None:
                self.stop_timer.cancel()
                self.stop_timer = None
            try:
                if self.pwm is not None and (self.pwm / "enable").read_text().strip() == "1":
                    (self.pwm / "enable").write_text("0")
                self.servo_on = False
                self.servo_status = "PWM off"
            except OSError as error:
                self.servo_status = str(error)
        self.changed.emit()

    @pyqtSlot(bool)
    def set_led(self, on):
        try:
            if self.led is None:
                gpio = Path("/sys/class/gpio")
                for bank in gpio.glob("gpiochip*"):
                    if (bank / "label").read_text().strip() == "gpio3":
                        number = int((bank / "base").read_text()) + 6
                        line = gpio / f"gpio{number}"
                        if not line.exists():
                            (gpio / "export").write_text(str(number))
                        self.led = line
                        break
                else:
                    raise OSError("GPIO3_A6 unavailable")
            # 释放引脚由模组上拉开灯，关闭时由 GPIO 拉低。
            (self.led / "direction").write_text("in" if on else "low")
            self.led_on = on
        except OSError as error:
            self.light_status = str(error)
            self.changed.emit()
            return
        self.changed.emit()
        self.refresh()

    @pyqtSlot()
    def refresh(self):
        if self.color_pending:
            return
        self.color_pending = True
        Thread(target=self.poll_color, daemon=True).start()

    def poll_color(self):
        if not COLOR_DEVICE.is_dir() or not COLOR_DRIVER.is_dir():
            self.color_read.emit(None, "Color sensor driver unavailable")
            return
        try:
            driver = COLOR_DEVICE / "driver"
            if driver.is_symlink() and driver.resolve() != COLOR_DRIVER:
                self.color_read.emit(None, "Color sensor bound to another driver")
                return
            if self.color_needs_rebind and driver.is_symlink():
                (COLOR_DRIVER / "unbind").write_text(COLOR_ADDRESS)
            rebound = not driver.is_symlink()
            if rebound:
                (COLOR_DRIVER / "bind").write_text(COLOR_ADDRESS)
            device = next(COLOR_DEVICE.glob("iio:device*"), None)
            if device is None:
                raise OSError("IIO device missing")
            if rebound:
                # 掉电会清空启用、积分时间和增益寄存器。重新绑定后恢复采样设置。
                (device / "in_intensity_integration_time").write_text("0.096000")
                (device / "in_intensity_calibscale").write_text("16")
                sleep(0.12)
            sample = {
                channel: int((device / f"in_intensity_{channel}_raw").read_text())
                for channel in COLOR_CHANNELS
            }
        except (OSError, ValueError):
            self.color_needs_rebind = True
            self.color_read.emit(None, "Sensor offline · reconnecting")
        else:
            self.color_needs_rebind = False
            self.color_read.emit(sample, "")

    @pyqtSlot(object, str)
    def update_color(self, sample, status):
        self.color_pending = False
        if sample is None:
            self.sample = {}
            self.light_status = status
        else:
            self.sample = sample
            self.sample_number += 1
            self.light_status = f"Live · sample {self.sample_number}"
        self.changed.emit()

    @pyqtSlot()
    def close_page(self):
        self.stop_servo()
        if self.led is not None:
            self.set_led(False)
