"""Sentence starts for the Xiao Ya pinyin model used by board announcements."""
from pathlib import Path
import re
import shutil


MARKER = "\ue000"
LEXICON = Path("/opt/edge-ai/mandarin-tts/announcement-lexicon.txt")
_SENTENCE_END = re.compile(r"([。！？!?]+|(?<!\d)\.+|\.(?!\d))")


def mark_sentences(text):
    # The synthesizer starts a new inference after sentence punctuation.
    # Keep the decimal point in measurements and leave terminal punctuation alone.
    parts = _SENTENCE_END.split(text.replace(MARKER, ""))
    for i in range(0, len(parts), 2):
        if any(char.isalnum() for char in parts[i]):
            parts[i] = MARKER + parts[i]
    return "".join(parts)


def write_lexicon(source, target):
    """Add four model blank phones before speech without changing ordinary words."""
    with Path(source).open("rb") as original, Path(target).open("wb") as extended:
        extended.write(f"{MARKER} _ _ _ _\n".encode())
        shutil.copyfileobj(original, extended)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Build the supplementary Mandarin announcement lexicon")
    parser.add_argument("source", type=Path)
    parser.add_argument("target", type=Path)
    args = parser.parse_args()
    write_lexicon(args.source, args.target)
