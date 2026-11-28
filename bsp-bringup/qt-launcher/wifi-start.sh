#!/bin/sh
set -eu

root=/mnt/qt-root
bundle=${1:-/mnt/qt-sd/wifi-test}
remote_link=${2:-/mnt/qt-sd/rk3568-qt/remote-link.sh}
app=/opt/qt-launcher
iface=wlan0
runtime=/run/board-wifi
run="$root$runtime"
wifi_pid=
dhcp_pid=
http_pid=

stop_mode() {
    for pid in "$http_pid" "$dhcp_pid" "$wifi_pid"; do
        if [ -n "$pid" ]; then
            kill "$pid" 2>/dev/null || true
            wait "$pid" 2>/dev/null || true
        fi
    done
    wifi_pid= dhcp_pid= http_pid=
    ip route del default dev "$iface" 2>/dev/null || true
    ip addr flush dev "$iface" scope global 2>/dev/null || true
}

publish() {
    printf '%s\n' "$1" >"$run/state.next"
    mv -f "$run/state.next" "$run/state"
}

start_station() {
    ip link set "$iface" up
    mkdir -p "$root/run/wpa_supplicant"
    chmod 700 "$root/run/wpa_supplicant"
    (umask 077; exec chroot "$root" /usr/sbin/wpa_supplicant -D nl80211 -i "$iface" -c /etc/wpa_supplicant/board-wifi.conf -O /run/wpa_supplicant) &
    wifi_pid=$!
    udhcpc -f -i "$iface" -p "$root/run/board-wifi-dhcp.pid" -s "$bundle/wifi-dhcp.sh" -t 4 -T 3 -A 10 &
    dhcp_pid=$!
}

start_ap() {
    chroot "$root" /usr/bin/python3 "$app/hotspot.py" prepare || return
    printf '' >"$run/udhcpd.leases"
    chroot "$root" /usr/bin/env LD_LIBRARY_PATH="$app/hotspot-runtime" "$app/hotspot-runtime/hostapd" "$runtime/hostapd.conf" &
    wifi_pid=$!
    attempt=0
    while ! chroot "$root" /usr/bin/python3 "$app/hotspot.py" ready 2>/dev/null; do
        [ "$attempt" -lt 20 ] && kill -0 "$wifi_pid" 2>/dev/null || return 1
        attempt=$((attempt + 1))
        sleep 0.25
    done
    ip addr replace 192.168.50.1/24 dev "$iface" || return
    udhcpd -f "$run/udhcpd.conf" &
    dhcp_pid=$!
    chroot "$root" /usr/bin/python3 "$app/hotspot.py" serve &
    http_pid=$!
    sleep 0.3
    kill -0 "$dhcp_pid" "$http_pid" 2>/dev/null
}

trap 'exit 0' TERM INT
trap stop_mode EXIT

if [ -f "$remote_link" ]; then
    /bin/sh "$remote_link" || echo "Unable to configure remote management link"
fi

printf %s "$bundle/firmware" >/sys/module/firmware_class/parameters/path
for module in rtw89_core rtw89_pci rtw89_8852b rtw89_8852be; do
    [ -d "/sys/module/$module" ] || insmod "$bundle/$module.ko"
done

mkdir -p "$run"
chmod 700 "$run"
cat >"$run/udhcpd.conf" <<EOF
interface $iface
start 192.168.50.20
end 192.168.50.79
max_leases 32
auto_time 3
lease_file $run/udhcpd.leases
pidfile $run/udhcpd.pid
option subnet 255.255.255.0
option lease 3600
EOF
# 上电默认接回保存的 Wi-Fi。只有用户切换时才开启热点。
mode=sta
publish sta
if [ -e "$run/request" ]; then unlink "$run/request"; fi
start_station
while :; do
    if [ -r "$run/request" ]; then
        read -r requested <"$run/request" || requested=
        unlink "$run/request"
        case "$requested:$mode" in
            ap:sta)
                publish starting-ap
                stop_mode
                if start_ap; then
                    mode=ap
                    publish ap
                else
                    stop_mode
                    start_station
                    publish failed
                fi
                ;;
            sta:ap)
                publish returning-sta
                stop_mode
                start_station
                mode=sta
                publish sta
                ;;
        esac
    fi
    if [ "$mode" = ap ] && ! kill -0 "$wifi_pid" "$dhcp_pid" "$http_pid" 2>/dev/null; then
        stop_mode
        start_station
        mode=sta
        publish failed
    fi
    sleep 0.5
done
