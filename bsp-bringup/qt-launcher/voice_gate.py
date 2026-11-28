"""免提录音入口。以 16 kHz、单声道、16 位 PCM 的 20 ms 帧判断人声。"""
import audioop
from collections import deque
import ctypes
from pathlib import Path


class SpeechGate:
    frame_size = 640

    def __init__(self):
        self.lib = ctypes.CDLL(str(Path(__file__).parent / "mixer/lib/libwebrtc_audio_processing.so.1"))
        ptr = ctypes.c_void_p
        self.lib.WebRtcVad_Create.restype = ptr
        self.lib.WebRtcVad_Init.argtypes = [ptr]
        self.lib.WebRtcVad_set_mode.argtypes = [ptr, ctypes.c_int]
        self.lib.WebRtcVad_Process.argtypes = [ptr, ctypes.c_int, ctypes.c_char_p, ctypes.c_size_t]
        self.lib.WebRtcVad_Free.argtypes = [ptr]
        self.handle = self.lib.WebRtcVad_Create()
        if not self.handle:
            raise RuntimeError("无法创建人声检测器")
        self.reset()

    def reset(self):
        self.lib.WebRtcVad_Init(self.handle)
        self.lib.WebRtcVad_set_mode(self.handle, 3)
        self.pending = bytearray()
        self.preroll = deque(maxlen=15)
        self.votes = deque(maxlen=10)
        self.noise = 40.0
        self.tail = 0

    def close(self):
        if self.handle:
            self.lib.WebRtcVad_Free(self.handle)
            self.handle = None

    def filter(self, pcm):
        self.pending.extend(pcm)
        out = bytearray()
        count = len(self.pending) // self.frame_size
        for i in range(count):
            start = i * self.frame_size
            frame = bytes(self.pending[start:start + self.frame_size])
            level = audioop.rms(audioop.bias(frame, 2, -audioop.avg(frame, 2)), 2)
            vad = self.lib.WebRtcVad_Process(self.handle, 16000, frame, self.frame_size // 2)
            if vad == 0:
                self.noise += .03 * (min(level, 1500) - self.noise)
            voiced = vad == 1 and level >= max(90, 2.5 * self.noise)
            self.votes.append(voiced)
            if self.tail:
                out.extend(frame)
                self.tail = 15 if voiced else self.tail - 1
            else:
                self.preroll.append(frame)
                if sum(self.votes) >= 7:
                    out.extend(b"".join(self.preroll))
                    self.preroll.clear()
                    self.tail = 15
                elif len(self.preroll) == self.preroll.maxlen:
                    # 送等长静音让识别器正常断句，保留最近的原声作起音缓冲。
                    out.extend(bytes(self.frame_size))
                    self.preroll.popleft()
        del self.pending[:count * self.frame_size]
        return bytes(out)
