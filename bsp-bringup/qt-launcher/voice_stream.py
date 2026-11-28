"""Persistent Mandarin decoder. Framed stdin carries start, PCM and finish."""
import json
from pathlib import Path
import struct
import sys


def run(source, output, model_dir):
    sys.path.insert(0, str(model_dir / "python"))
    from vosk import KaldiRecognizer, Model, SetLogLevel
    SetLogLevel(-1)
    profile = Path(__file__).with_name("voice-model")
    model = Model(str(profile if (profile / "am").is_dir() else model_dir / "vosk-model-small-cn-0.22"))
    recognize(source, output, model)


def recognize(source, output, model):
    from vosk import KaldiRecognizer
    decoder = None
    parts = []
    previous = ""
    while header := source.read(9):
        action, serial, size = struct.unpack("!cII", header)
        if size > 2 * 1024 * 1024:
            return
        data = source.read(size)
        if len(data) != size:
            return
        if action in (b"S", b"L"):
            continuous = action == b"L"
            remainder = b""
            decoder = KaldiRecognizer(model, 16000)
            parts = []
            previous = ""
        elif action == b"C":
            decoder = None
        elif decoder is not None:
            final = action == b"F"
            data = remainder + data
            aligned = len(data) - len(data) % 2
            remainder = data[aligned:]
            if final or (aligned and decoder.AcceptWaveform(data[:aligned])):
                result = decoder.FinalResult() if final else decoder.Result()
                if continuous:
                    segment = json.loads(result)["text"].strip()
                    if segment:
                        print(json.dumps([serial, True, segment]), file=output, flush=True)
                    previous = ""
                    continue
                parts.append(json.loads(result)["text"])
                partial = ""
            else:
                partial = json.loads(decoder.PartialResult())["partial"]
            text = " ".join(parts + [partial]).strip()
            if final or text != previous:
                print(json.dumps([serial, final, text]), file=output, flush=True)
                previous = text
            if final:
                decoder = None


if __name__ == "__main__":
    run(sys.stdin.buffer, sys.stdout, Path(sys.argv[1]))
