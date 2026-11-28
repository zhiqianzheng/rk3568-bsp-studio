#!/bin/sh
# 从公开归档还原板级源码。可用 ARCHIVE_DIR 指定本地缓存。
set -eu
repo=$(CDPATH= cd -- "$(dirname "$0")/.." && pwd)
out=${1:-"$repo/work"}
mkdir -p "$out"
out=$(cd "$out" && pwd)
cache=${ARCHIVE_DIR:-"$out/downloads"}
mkdir -p "$cache"
prepare() {
    name=$1 rev=$2 digest=$3
    target="$out/$name"
    [ ! -e "$target" ] || { echo "目录已存在 $target" >&2; exit 1; }
    archive="$cache/$name.tar.gz"
    if [ ! -f "$archive" ]; then
        curl --fail --location --retry 3 "https://codeload.github.com/rockchip-linux/$name/tar.gz/$rev" -o "$archive.part"
        mv "$archive.part" "$archive"
    fi
    printf '%s  %s\n' "$digest" "$archive" | sha256sum -c -
    tmp=$(mktemp -d "$out/.$name.XXXXXX")
    tar xzf "$archive" --strip-components=1 -C "$tmp"
    if [ -d "$repo/bsp/$name" ]; then cp -a "$repo/bsp/$name/." "$tmp/"; fi
    mv "$tmp" "$target"
}
prepare kernel 77168c8d5ab82399f65a80e9f807b50ba37cf483 aba6a6b4085e7a6692dd4f1116e9f4e135d2fca4d06cf3f4d4d4c42ba961c074
prepare u-boot 1c535d65b8509f388d09e49fb6961f49fda35a1d 6e369de9f872f51402b10cd5eb9e086a9453cfa1a03b1dd37f85a8bdfe0d4cdb
prepare rkbin 3e288fe814e059dd06833495f845cab04ac20a5c db37f808d90033293e401b5db890aff37e2418a6af14bdfcd8e93ab98397edd8
