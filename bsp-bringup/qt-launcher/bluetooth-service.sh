#!/bin/sh
set -eu

launcher=/opt/qt-launcher
runtime="$launcher/bluetooth-runtime"
export LD_LIBRARY_PATH="$runtime/lib"
export DBUS_SYSTEM_BUS_ADDRESS=unix:path=/run/rk3568-bluetooth/bus

mkdir -p /run/rk3568-bluetooth
chmod 700 /run/rk3568-bluetooth
if [ -S /run/rk3568-bluetooth/bus ]; then unlink /run/rk3568-bluetooth/bus; fi

"$runtime/bin/dbus-daemon" --nofork --config-file="$launcher/bluetooth-bus.conf" &
bus_pid=$!
bluez_pid=
audio_pid=

stop_service() {
    trap - TERM INT EXIT
    if [ -n "$audio_pid" ]; then kill "$audio_pid" 2>/dev/null || true; fi
    if [ -n "$bluez_pid" ]; then
        kill "$bluez_pid" 2>/dev/null || true
        wait "$bluez_pid" 2>/dev/null || true
    fi
    kill "$bus_pid" 2>/dev/null || true
    wait "$bus_pid" 2>/dev/null || true
}
trap stop_service EXIT
trap 'exit 0' TERM INT

attempt=0
while [ ! -S /run/rk3568-bluetooth/bus ]; do
    [ "$attempt" -lt 30 ] && kill -0 "$bus_pid" 2>/dev/null || exit 1
    attempt=$((attempt + 1))
    sleep 0.1
done

"$runtime/bin/bluetoothd" --nodetach --configfile="$launcher/bluetooth-main.conf" &
bluez_pid=$!
if [ -x "$launcher/a2dp/bluealsa" ]; then
    LD_LIBRARY_PATH="$launcher/a2dp/lib:$LD_LIBRARY_PATH" "$launcher/a2dp/bluealsa" -p a2dp-source &
    audio_pid=$!
fi
wait "$bluez_pid"
