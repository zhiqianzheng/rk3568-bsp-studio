#!/bin/sh
# The PCIe 2.5 GbE port connected to the router carries remote desktop traffic.
set -eu
for nic in /sys/bus/pci/devices/0001:11:00.0/net/*; do
    [ -d "$nic" ] || continue
    dev=${nic##*/}
    if [ -n "${RK_MANAGEMENT_MAC:-}" ] && [ "$(cat "$nic/address")" != "$RK_MANAGEMENT_MAC" ]; then
        ip link set "$dev" down
        ip link set "$dev" address "$RK_MANAGEMENT_MAC"
    fi
    ip link set "$dev" up
    ip addr replace 172.27.64.2/30 dev "$dev"
    for attempt in 1 2 3 4 5 6 7 8; do
        if [ "$(cat "$nic/carrier" 2>/dev/null)" = 1 ]; then
            ping -c 1 -W 1 -I "$dev" 172.27.64.1 >/dev/null 2>&1 || true
            break
        fi
        sleep 0.5
    done
    echo "Qt remote desktop management link: $dev"
    exit 0
done
echo "Qt remote desktop management port unavailable"
