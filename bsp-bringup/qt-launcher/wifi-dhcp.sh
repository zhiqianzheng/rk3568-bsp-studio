#!/bin/sh
set -eu

/usr/share/udhcpc/default.script "$@"
case "$1" in
    bound|renew)
        # Qt 的 Debian 根目录有自己的 resolv.conf，跟随无线 DHCP 的 DNS。
        cp /etc/resolv.conf /mnt/qt-root/etc/resolv.conf.wifi-new
        mv -f /mnt/qt-root/etc/resolv.conf.wifi-new /mnt/qt-root/etc/resolv.conf
        ;;
esac
