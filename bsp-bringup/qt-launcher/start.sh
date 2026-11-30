#!/bin/sh
set -eu

for module in ch341 xpad; do
    if [ ! -d "/sys/module/$module" ]; then
        /opt/qt-launcher/bin/busybox insmod "/opt/qt-launcher/usb-drivers/$module.ko" ||
            echo "USB module $module failed to load"
    fi
done

# Existing eMMC kernels need the printer-class module; rebuilt kernels include it.
if [ ! -d /sys/bus/usb/drivers/usblp ]; then
    /opt/qt-launcher/bin/busybox insmod /opt/qt-launcher/usb-drivers/usblp.ko ||
        echo "USB printer class driver failed to load"
fi

driver=/opt/qt-launcher/drivers/srf04.ko
if [ -r "$driver" ] && [ ! -d /sys/module/srf04 ]; then
    /opt/qt-launcher/bin/busybox insmod "$driver" || echo "Ultrasonic IIO driver failed to load"
fi
for module in rc-core ir-nec-decoder gpio-ir-recv pwm-ir-tx; do
    sysname=$(printf '%s' "$module" | tr - _)
    if [ ! -d "/sys/module/$sysname" ] && [ -r "/opt/qt-launcher/drivers/$module.ko" ]; then
        /opt/qt-launcher/bin/busybox insmod "/opt/qt-launcher/drivers/$module.ko" ||
            echo "Infrared module $module failed to load"
    fi
done
for sensor in /sys/bus/platform/devices/ultrasonic-sensor/iio:device*; do
    if [ -r "$sensor/in_distance_raw" ]; then
        echo "Ultrasonic IIO ready"
        break
    fi
done
strip=/sys/bus/spi/devices/spi3.0
if [ -e "$strip/driver_override" ] && [ ! -L "$strip/driver" ]; then
    if printf '%s' spidev >"$strip/driver_override" &&
       printf '%s' spi3.0 >/sys/bus/spi/drivers/spidev/bind; then
        echo "RGB strip SPI ready"
    fi
fi

export QT_QPA_PLATFORM=linuxfb:fb=/dev/fb0
export QT_QUICK_BACKEND=software
export QT_QPA_FB_NO_LIBINPUT=1
export QT_QPA_FB_HIDECURSOR=1
export XDG_RUNTIME_DIR=/tmp/qt-launcher-runtime
mkdir -m 700 -p "$XDG_RUNTIME_DIR"

for input in /sys/class/input/event*; do
    [ -r "$input/device/name" ] || continue
    case "$(cat "$input/device/name")" in
        Goodix*) export QT_QPA_EVDEV_TOUCHSCREEN_PARAMETERS="/dev/input/${input##*/}:rotate=180"; break ;;
    esac
done

export PREVIEW_GAMMA=${PREVIEW_GAMMA:-0.73}
export PREVIEW_BLUE_GAIN=${PREVIEW_BLUE_GAIN:-1.0}
export PREVIEW_AUTO_WB=${PREVIEW_AUTO_WB:-1}
if [ "${QT_LAUNCHER_CAMERA_AIQ:-0}" = 1 ]; then
    export PREVIEW_AUTO_WB=0 PREVIEW_GAMMA=1 PREVIEW_BLUE_GAIN=1
fi
export ALSA_CONFIG_PATH=/opt/qt-launcher/audio-client.conf
export PULSE_SERVER=unix:/run/qt-audio/native PULSE_COOKIE=/run/qt-audio/cookie
if ! /opt/qt-launcher/mixer/pactl info >/dev/null 2>&1; then
    rm -f /run/qt-audio/native
    /bin/sh /opt/qt-launcher/audio-server || echo "Audio server startup failed" >&2
fi
/usr/bin/python3 /opt/qt-launcher/watch_log.py </dev/null &
exec /usr/bin/python3 /opt/qt-launcher/ota_boot.py "$@"
