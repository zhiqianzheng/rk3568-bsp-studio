"""连续播报共用 PulseAudio 流。每句实际播放结束后通知 Qt，以便插入刷卡消息。"""
import ctypes as c
from functools import lru_cache
import json
import math
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import time
import wave

from sensor_speech import RATE


PULSE_SOCKET = Path("/run/qt-audio/native")
COLD_LEAD_MS = 550
WARM_LEAD_MS = 100
WARM_GAP_SECONDS = 0.30


@lru_cache(maxsize=8)
def speaker_lead(rate, width, channels, milliseconds):
    """Wake the output with quiet AC before the first sample of speech."""
    frames = rate * milliseconds // 1000
    ramp = max(1, rate * 15 // 1000)
    # 40 Hz at -48 dBFS peak for 16-bit speech, with a soft start and end.
    peak = max(1, (1 << (8 * width - 1)) // 256)
    center = 128 if width == 1 else 0  # 8-bit PCM WAV is unsigned.
    data = bytearray()
    for i in range(frames):
        envelope = min(i, frames - 1 - i, ramp) / ramp
        value = center + round(peak * envelope * math.sin(2 * math.pi * 40 * i / rate))
        data.extend(value.to_bytes(width, "little", signed=width != 1) * channels)
    return bytes(data)


class SampleSpec(c.Structure):
    _fields_ = [("format", c.c_int), ("rate", c.c_uint32), ("channels", c.c_uint8)]


class BufferAttr(c.Structure):
    _fields_ = [(name, c.c_uint32) for name in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]


class Output:
    def __init__(self):
        self.stream = None
        self.lib = None
        self.last_drain = None
        self.wake_started = None

    def open(self):
        if self.lib is None:
            self.lib = c.CDLL("libpulse-simple.so.0")
            lib = self.lib
            lib.pa_simple_new.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_char_p, c.c_char_p,
                                          c.POINTER(SampleSpec), c.c_void_p, c.POINTER(BufferAttr), c.c_void_p]
            lib.pa_simple_new.restype = c.c_void_p
            lib.pa_simple_write.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t, c.c_void_p]
            lib.pa_simple_drain.argtypes = [c.c_void_p, c.c_void_p]
            lib.pa_simple_flush.argtypes = [c.c_void_p, c.c_void_p]
            lib.pa_simple_free.argtypes = [c.c_void_p]
            lib.pa_simple_free.restype = None
        os.environ["PULSE_COOKIE"] = str(PULSE_SOCKET.with_name("cookie"))
        spec = SampleSpec(3, RATE, 1)  # PA_SAMPLE_S16LE
        attr = BufferAttr(0xffffffff, RATE * 2 * 60 // 1000, 0xffffffff, 0xffffffff, 0xffffffff)
        self.stream = self.lib.pa_simple_new(os.fsencode(f"unix:{PULSE_SOCKET}"), b"Qt announcements", 1, None,
                                             b"Mandarin", c.byref(spec), None, c.byref(attr), None)
        if not self.stream:
            raise OSError("cannot open announcement stream")

    def close(self):
        if self.stream:
            self.lib.pa_simple_free(self.stream)
            self.stream = None
        self.last_drain = None
        self.wake_started = None

    def play(self, path, interrupted=None):
        with wave.open(path, "rb") as src:
            params = src.getparams()
            audio = src.readframes(params.nframes)
        native = (params.nchannels, params.sampwidth, params.framerate) == (1, 2, RATE) and PULSE_SOCKET.is_socket()
        # A drained stream can still be open when another independent request arrives.
        warm = (native and self.last_drain is not None
                and time.monotonic() - self.last_drain < WARM_GAP_SECONDS)
        now = time.monotonic()
        if native and self.wake_started is not None and self.last_drain is None:
            lead_ms = max(WARM_LEAD_MS, COLD_LEAD_MS - int((now - self.wake_started) * 1000))
        else:
            lead_ms = WARM_LEAD_MS if warm else COLD_LEAD_MS
            self.wake_started = now - (COLD_LEAD_MS - lead_ms) / 1000
        self.last_drain = None
        data = speaker_lead(params.framerate, params.sampwidth, params.nchannels, lead_ms) + audio
        if native:
            if not self.stream:
                self.open()
            chunk = RATE * 2 // 50 if interrupted else len(data)
            for offset in range(0, len(data), chunk):
                if interrupted and interrupted():
                    if self.lib.pa_simple_flush(self.stream, None) < 0:
                        raise OSError("cannot flush announcement stream")
                    return False
                block = data[offset:offset + chunk]
                if self.lib.pa_simple_write(self.stream, block, len(block), None) < 0:
                    raise OSError("audio output failed")
            if self.lib.pa_simple_drain(self.stream, None) < 0:
                raise OSError("audio output failed")
            self.last_drain = time.monotonic()
        else:
            self.close()
            with tempfile.TemporaryDirectory() as tmp:
                dest = str(Path(tmp) / "speech.wav")
                with wave.open(dest, "wb") as wav:
                    wav.setparams(params)
                    wav.writeframes(data)
                args = ["/bin/sh", str(Path(__file__).with_name("play-music")), dest]
                if interrupted is None:
                    subprocess.run(args, check=True)
                else:
                    with subprocess.Popen(args) as process:
                        while process.poll() is None:
                            if interrupted():
                                process.kill()
                                return False
                            time.sleep(.015)
                        if process.returncode:
                            raise OSError("audio output failed")
        return True


class Commands:
    """Keep only the newest complete command while an earlier clip is playing."""
    def __init__(self, fd):
        self.fd = fd
        self.buffer = b""
        self.latest = None
        self.closed = False

    def read(self, timeout=0):
        while select.select([self.fd], [], [], timeout)[0]:
            data = os.read(self.fd, 65536)
            if not data:
                self.closed = True
                break
            self.buffer += data
            lines = self.buffer.split(b"\n")
            self.buffer = lines.pop()
            if lines:
                self.latest = json.loads(lines[-1])
            timeout = 0
        return self.closed or self.latest is not None


def main():
    os.setpgid(0, 0)  # 停止播报时一并结束备用播放器。
    output = Output()
    commands = Commands(sys.stdin.fileno())
    try:
        while not commands.closed:
            if commands.latest is None and not commands.read(1.5 if output.stream else None):
                output.close()
                continue
            if commands.closed:
                break
            serial, path, text = commands.latest
            commands.latest = None
            if text:
                # Dynamic items such as SSIDs have no recording. Render them locally in milliseconds.
                subprocess.run(["espeak-ng", "-v", "cmn", "-s", "165", "-w", path, "--stdin"],
                               input=text.encode(), check=True)
            if path and output.play(path, commands.read):
                print(serial, flush=True)
    finally:
        output.close()


if __name__ == "__main__":
    main()
