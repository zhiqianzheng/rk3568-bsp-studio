#!/usr/bin/env python3
"""Use an existing UART logger to stop an RK3568 reboot in U-Boot."""

import argparse
import os
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log", type=Path, help="Live output file of the serial logger")
    parser.add_argument("--serial", default="/dev/ttyUSB0")
    parser.add_argument("--timeout", type=float, default=30)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--shell", action="store_true", help="Reboot from a Linux maintenance shell")
    mode.add_argument("--wait-reset", action="store_true", help="Watch for an externally triggered reset")
    args = parser.parse_args()

    deadline = time.monotonic() + args.timeout
    countdown = b"Hit key to stop autoboot"
    with args.log.open("rb") as log, open(args.serial, "wb", buffering=0) as serial:
        log.seek(0, os.SEEK_END)
        if not args.wait_reset:
            command = b"sync; reboot -f" if args.shell else b"rk3568-reboot"
            serial.write(b"\r" + command + b"\r")

        recent = b""
        stopping = False
        while time.monotonic() < deadline:
            recent = (recent + log.read())[-8192:]
            if not stopping and countdown in recent:
                recent = recent.rsplit(countdown, 1)[1]
                stopping = True
            if stopping:
                if b"=> " in recent:
                    print("U-Boot prompt captured.")
                    return 0
                serial.write(b"\x03")
            time.sleep(0.05)

    print("Timed out while waiting for U-Boot." if stopping else "No reboot countdown received.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
