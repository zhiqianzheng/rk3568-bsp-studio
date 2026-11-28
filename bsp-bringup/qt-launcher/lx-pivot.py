"""Enter the SD image and drop privileges before loading any program from it."""
import ctypes
import os
import sys

os.chdir(sys.argv[1])
libc = ctypes.CDLL(None, use_errno=True)
# Linux arm64 pivot_root, inside the launcher's private mount namespace.
if libc.syscall(41, b".", b".") or libc.umount2(b".", 2):
    raise OSError(ctypes.get_errno(), "pivot_root")
os.chdir("/")
os.setgroups([])
os.setgid(1200)
os.setuid(1200)
env = {"PATH": "/usr/bin:/bin"}
if os.path.exists("/run/qt-audio-native"):
    env.update(LD_LIBRARY_PATH="/run/qt-audio-libs", PULSE_SERVER="unix:/run/qt-audio-native", PULSE_COOKIE="/run/qt-audio-cookie")
os.execve("/bin/sh", ["sh", "/usr/local/bin/lx-display", *sys.argv[2:]], env)
