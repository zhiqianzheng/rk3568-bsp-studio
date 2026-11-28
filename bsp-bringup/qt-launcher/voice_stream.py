"""Streaming Chinese/English recognition for board dictation and the private accelerator."""
import json
import os
from pathlib import Path
import struct
import sys
import wave

BOARD_MODEL = Path("/opt/edge-ai/mandarin-tts/zh-en")
HEADER = struct.Struct("!cII")


def load_model(directory):
    runtime = directory / "runtime"
    if runtime.is_dir():
        os.environ["OPENBLAS_NUM_THREADS"] = "1"
        sys.path.insert(0, str(runtime))
    import sherpa_onnx
    return sherpa_onnx.OnlineRecognizer.from_transducer(
        tokens=str(directory / "tokens.txt"), encoder=str(directory / "encoder.onnx"),
        decoder=str(directory / "decoder.onnx"), joiner=str(directory / "joiner.onnx"),
        num_threads=2, enable_endpoint_detection=True, rule2_min_trailing_silence=0.9,
        decoding_method="greedy_search")


class Utterance:
    def __init__(self, model, rate=16000):
        self.model = model
        self.stream = model.create_stream()
        self.rate = rate
        self.remainder = b""

    def feed(self, data, final=False):
        import numpy as np
        data = self.remainder + data
        size = len(data) & ~1
        self.remainder = data[size:]
        if size:
            samples = np.frombuffer(data[:size], dtype="<i2").astype(np.float32) / 32768
            self.stream.accept_waveform(self.rate, samples)
        if final:
            # Supply the encoder's right context at push-to-talk release.
            self.stream.accept_waveform(self.rate, np.zeros(self.rate//2, dtype=np.float32))
            self.stream.input_finished()
        while self.model.is_ready(self.stream):
            self.model.decode_stream(self.stream)
        return self.model.get_result(self.stream).strip()


def recognize(source, output, model):
    current = None
    while header := source.read(HEADER.size):
        if len(header) != HEADER.size:
            return
        action, serial, size = HEADER.unpack(header)
        if size > 2 * 1024 * 1024:
            return
        data = source.read(size)
        if len(data) != size:
            return
        if action in (b"S", b"L"):
            current = Utterance(model)
            active_id = serial
            continuous = action == b"L"
            waiting_for_sound = True
            committed = []
            previous = ""
        elif current is not None and serial == active_id:
            if action == b"C":
                current = None
                continue
            if action not in (b"D", b"F"):
                continue
            final = action == b"F"
            # The hands-free VAD sends digital silence while the room is quiet.
            if continuous and waiting_for_sound and not final and data.count(0) == len(data):
                continue
            waiting_for_sound = False
            segment = current.feed(data, final)
            endpoint = not final and model.is_endpoint(current.stream)
            if endpoint and not continuous and segment:
                committed.append(segment)
            text = " ".join(committed + ([] if endpoint and not continuous else [segment])).strip()
            deliver = final or (continuous and endpoint and bool(segment))
            if deliver or text != previous:
                print(json.dumps([serial, deliver, text]), file=output, flush=True)
            previous = "" if continuous and endpoint else text
            if final:
                current = None
            elif endpoint:
                model.reset(current.stream)
                waiting_for_sound = True


def transcribe(path):
    with wave.open(str(path), "rb") as audio:
        if audio.getnchannels()!=1 or audio.getsampwidth()!=2 or audio.getcomptype()!="NONE":
            raise ValueError("需要单声道 16 位 PCM WAV")
        session = Utterance(load_model(BOARD_MODEL), audio.getframerate())
        while data := audio.readframes(4000):
            text = session.feed(data)
            if session.model.is_endpoint(session.stream):
                if text:
                    print(text, flush=True)
                session.model.reset(session.stream)
        print(session.feed(b"", True), flush=True)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--wav"]:
        transcribe(sys.argv[2])
    else:
        recognize(sys.stdin.buffer, sys.stdout, load_model(BOARD_MODEL))
