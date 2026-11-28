#!/usr/bin/env python3
"""Recognize a 16-bit mono PCM WAV file with the local Mandarin Vosk model."""
import argparse
import json
from pathlib import Path
import wave

from vosk import KaldiRecognizer, Model, SetLogLevel

parser = argparse.ArgumentParser()
parser.add_argument("audio", type=Path)
args = parser.parse_args()
SetLogLevel(-1)
with wave.open(str(args.audio), "rb") as audio:
    if audio.getnchannels() != 1 or audio.getsampwidth() != 2 or audio.getcomptype() != "NONE":
        parser.error("expected a mono 16-bit PCM WAV")
    recognizer = KaldiRecognizer(
        Model(str(Path(__file__).with_name("vosk-model-small-cn-0.22"))),
        audio.getframerate(),
    )
    while chunk := audio.readframes(4000):
        if recognizer.AcceptWaveform(chunk):
            print(json.loads(recognizer.Result())["text"], flush=True)
    tail = json.loads(recognizer.FinalResult())["text"]
    if tail:
        print(tail, flush=True)
