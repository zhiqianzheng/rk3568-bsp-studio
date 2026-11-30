from pathlib import Path
import tempfile
import unittest

from speech_onset import MARKER, mark_sentences, write_lexicon


class SpeechOnsetTests(unittest.TestCase):
    def test_marks_sentences_and_preserves_numbers(self):
        original = "现在是十八点。系统已运行1.5小时！气温为23.6度。"
        marked = mark_sentences(original)
        self.assertEqual(marked, f"{MARKER}现在是十八点。{MARKER}系统已运行1.5小时！{MARKER}气温为23.6度。")
        self.assertEqual(marked.replace(MARKER, ""), original)
        self.assertEqual(mark_sentences(marked), marked)
        self.assertEqual(mark_sentences("……！？"), "……！？")
        self.assertEqual(mark_sentences("！？"), "！？")
        self.assertEqual(mark_sentences(""), "")

    def test_lexicon_retains_original_pronunciations(self):
        with tempfile.TemporaryDirectory() as folder:
            source, target = (Path(folder) / name for name in ("source.txt", "announcements.txt"))
            original = "乙 y i 3 _\n数字 sh u 4 _ z i 4 _\n".encode()
            source.write_bytes(original)
            write_lexicon(source, target)
            self.assertEqual(target.read_bytes(), f"{MARKER} _ _ _ _\n".encode() + original)
            self.assertEqual(source.read_bytes(), original)
