"""开发电脑上的本地模型服务，以及板端可回退的语音合成入口。"""
import io
import os
from pathlib import Path
import socket
import socketserver
import struct
import subprocess
import sys
import threading
import wave

BOARD_SOCKET = "/home/boardterm/.rk-voice.sock"
ENGINE = "/opt/edge-ai/mandarin-tts/bin/mandarin-tts"


def read_exact(stream, length):
    data = stream.read(length)
    if len(data) != length:
        raise EOFError("voice connection ended")
    return data


def serve(path, model_root):
    import numpy as np
    import sherpa_onnx as so
    from vosk import Model, SetLogLevel
    from voice_stream import recognize

    SetLogLevel(-1)
    asr = Model(str(model_root / "voice/vosk-model-small-cn-0.22"))
    model = Path.home() / ".local/share/rk3568-voice/models/melo-zh"
    melo = (model / "model.onnx").is_file()
    if not melo:
        model = model_root / "mandarin-tts/vits-piper-zh_CN-xiao_ya-medium-int8"
    vits = so.OfflineTtsVitsModelConfig(model=str(model / "model.onnx" if melo else next(model.glob("*.onnx"))),
                                       lexicon=str(model / "lexicon.txt"), tokens=str(model / "tokens.txt"),
                                       dict_dir=str(model / "dict") if melo else "")
    config = so.OfflineTtsModelConfig(vits=vits, num_threads=3)
    rules = ",".join(str(model / (name + ".fst")) for name in ("phone", "date", "number"))
    speaker = so.OfflineTts(so.OfflineTtsConfig(model=config, rule_fsts=rules))
    synth_lock = threading.Lock()

    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            try:
                mode = self.rfile.readline(3)
                if mode == b"A\n":
                    output = io.TextIOWrapper(self.wfile, encoding="utf8", write_through=True)
                    try:
                        recognize(self.rfile, output, asr)
                    finally:
                        output.detach()
                elif mode == b"T\n":
                    size, = struct.unpack("!I", read_exact(self.rfile, 4))
                    if not 0 < size <= 2048:
                        return
                    text = read_exact(self.rfile, size).decode()
                    with synth_lock:
                        audio = speaker.generate(text, speed=.96)
                    buffer = io.BytesIO()
                    with wave.open(buffer, "wb") as wav:
                        wav.setparams((1, 2, audio.sample_rate, 0, "NONE", ""))
                        wav.writeframes((np.clip(audio.samples, -1, 1)*32767).astype("<i2").tobytes())
                    body = buffer.getvalue()
                    self.wfile.write(struct.pack("!I", len(body)) + body)
            except (OSError, EOFError, ValueError):
                return

    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True

    os.umask(0o077)
    Path(path).unlink(missing_ok=True)
    with Server(path, Handler) as server:
        server.serve_forever()


def synthesize(target):
    local = None
    try:
        while True:
            text = bytearray()
            while (char := sys.stdin.buffer.read(1)) and char != b"\0":
                text.extend(char)
            if not char:
                return
            try:
                with socket.socket(socket.AF_UNIX) as sock:
                    sock.settimeout(.5)
                    sock.connect(BOARD_SOCKET)
                    sock.settimeout(5)
                    sock.sendall(b"T\n" + struct.pack("!I", len(text)) + text)
                    with sock.makefile("rb") as stream:
                        size, = struct.unpack("!I", read_exact(stream, 4))
                        if not 44 < size <= 8 * 1024 * 1024:
                            raise ValueError("invalid audio size")
                        target.write_bytes(read_exact(stream, size))
                result = "done"
            except (OSError, EOFError, ValueError):
                if local is None or local.poll() is not None:
                    local = subprocess.Popen([ENGINE, str(target)], stdin=-1, stdout=-1)
                local.stdin.write(text + b"\0")
                local.stdin.flush()
                result = local.stdout.readline().decode().strip()
            print(result, flush=True)
    finally:
        if local:
            local.stdin.close()
            local.wait()


if __name__ == "__main__":
    if sys.argv[1] == "serve":
        serve(sys.argv[2], Path(sys.argv[3]))
    else:
        synthesize(Path(sys.argv[2]))
