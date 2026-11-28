"""连续播报共用 PulseAudio 流。每句实际播放结束后通知 Qt，以便插入刷卡消息。"""
import ctypes as c
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import wave

from sensor_speech import RATE


class SampleSpec(c.Structure):
    _fields_ = [("format", c.c_int), ("rate", c.c_uint32), ("channels", c.c_uint8)]


class BufferAttr(c.Structure):
    _fields_ = [(name, c.c_uint32) for name in ("maxlength", "tlength", "prebuf", "minreq", "fragsize")]


class Output:
    def __init__(self):
        self.stream = None
        self.lib = None

    def open(self):
        if self.lib is None:
            self.lib = c.CDLL("libpulse-simple.so.0")
            lib = self.lib
            lib.pa_simple_new.argtypes = [c.c_char_p, c.c_char_p, c.c_int, c.c_char_p, c.c_char_p,
                                          c.POINTER(SampleSpec), c.c_void_p, c.POINTER(BufferAttr), c.c_void_p]
            lib.pa_simple_new.restype = c.c_void_p
            lib.pa_simple_write.argtypes = [c.c_void_p, c.c_void_p, c.c_size_t, c.c_void_p]
            lib.pa_simple_drain.argtypes = [c.c_void_p, c.c_void_p]
            lib.pa_simple_free.argtypes = [c.c_void_p]
            lib.pa_simple_free.restype = None
        os.environ["PULSE_COOKIE"] = "/run/qt-audio/cookie"
        spec = SampleSpec(3, RATE, 1)  # PA_SAMPLE_S16LE
        attr = BufferAttr(0xffffffff, RATE * 2 // 4, 0xffffffff, 0xffffffff, 0xffffffff)
        self.stream = self.lib.pa_simple_new(b"unix:/run/qt-audio/native", b"Qt announcements", 1, None,
                                             b"Mandarin", c.byref(spec), None, c.byref(attr), None)
        if not self.stream:
            raise OSError("cannot open announcement stream")

    def close(self):
        if self.stream:
            self.lib.pa_simple_free(self.stream)
            self.stream = None

    def play(self, path):
        with wave.open(path, "rb") as src:
            params = src.getparams()
            audio = src.readframes(params.nframes)
        first = not self.stream
        lead_frames = params.framerate * (400 if first else 60) // 1000
        data = bytes(lead_frames * params.sampwidth * params.nchannels) + audio
        if (params.nchannels, params.sampwidth, params.framerate) == (1, 2, RATE) and Path("/run/qt-audio/native").is_socket():
            if first:
                self.open()
            if self.lib.pa_simple_write(self.stream, data, len(data), None) < 0 or self.lib.pa_simple_drain(self.stream, None) < 0:
                raise OSError("audio output failed")
        else:
            self.close()
            with tempfile.TemporaryDirectory() as tmp:
                dest = str(Path(tmp) / "speech.wav")
                with wave.open(dest, "wb") as wav:
                    wav.setparams(params)
                    wav.writeframes(data)
                subprocess.run(["/bin/sh", str(Path(__file__).with_name("play-music")), dest], check=True)


def main():
    os.setpgid(0, 0)  # 停止播报时一并结束备用播放器。
    output = Output()
    try:
        while True:
            if output.stream and not select.select([sys.stdin], [], [], 1.5)[0]:
                output.close()
            path = sys.stdin.buffer.readline()
            if not path:
                break
            output.play(os.fsdecode(path.rstrip(b"\n")))
            print("done", flush=True)
    finally:
        output.close()


if __name__ == "__main__":
    main()
