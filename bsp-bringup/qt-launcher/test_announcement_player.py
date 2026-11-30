import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch
import wave

import announcement_player as player


class AnnouncementPlayerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "speech.wav"

    def source(self, rate, width, channels):
        # A distinctive first frame makes even a one-frame trim detectable.
        audio = bytes(range(1, 1 + width * channels)) * 50
        with wave.open(str(self.path), "wb") as wav:
            wav.setparams((channels, width, rate, 0, "NONE", "not compressed"))
            wav.writeframes(audio)
        return audio

    def test_cold_queued_idle_and_reopened_stream(self):
        rate = player.RATE
        audio = self.source(rate, 2, 1)
        output = player.Output()
        lib = Mock()
        lib.pa_simple_write.return_value = lib.pa_simple_drain.return_value = 0
        output.lib = lib
        with patch.object(player, "PULSE_SOCKET") as sock, patch.object(output, "open") as open_stream:
            sock.is_socket.return_value = True
            open_stream.side_effect = lambda: setattr(output, "stream", 1)
            for now, lead_ms in ((1, player.COLD_LEAD_MS), (1.05, player.WARM_LEAD_MS),
                                 (2, player.COLD_LEAD_MS)):
                with patch.object(player.time, "monotonic", return_value=now):
                    output.play(os.fspath(self.path))
                _, data, size, _ = lib.pa_simple_write.call_args.args
                lead_size = (rate * lead_ms // 1000) * 2
                self.assertEqual((data[lead_size:], size), (audio, len(data)))
                self.assertTrue(any(data[:lead_size]))
            open_stream.assert_called_once()
            output.close()
            with patch.object(player.time, "monotonic", return_value=2.01):
                output.play(os.fspath(self.path))
            self.assertEqual(lib.pa_simple_write.call_args.args[1],
                             player.speaker_lead(rate, 2, 1, player.COLD_LEAD_MS) + audio)
            self.assertEqual(lib.pa_simple_drain.call_count, 4)

    def test_fallback_pcm_width_and_channels(self):
        def check_wave(args, check):
            with wave.open(args[-1], "rb") as wav:
                self.assertEqual((wav.getframerate(), wav.getsampwidth(), wav.getnchannels()), (rate, width, 2))
                lead = wav.readframes(rate * player.COLD_LEAD_MS // 1000)
                self.assertEqual(wav.readframes(wav.getnframes()), audio)
            samples = [int.from_bytes(lead[i:i+width], "little", signed=width != 1)
                       for i in range(0, len(lead), width)]
            mid = 128 if width == 1 else 0
            self.assertEqual(samples[::2], samples[1::2])
            self.assertEqual((samples[0], samples[-1]), (mid, mid))
            self.assertLess(min(samples), mid)
            self.assertGreater(max(samples), mid)

        rate = 16000
        output = player.Output()
        with patch.object(player.subprocess, "run", side_effect=check_wave):
            for width in (1, 2, 3, 4):
                with self.subTest(width=width):
                    audio = self.source(rate, width, 2)
                    output.play(os.fspath(self.path))

    def test_newest_command_interrupts_and_flushes_the_native_stream(self):
        self.source(player.RATE, 2, 1)
        fd, writer = os.pipe()
        self.addCleanup(os.close, fd)
        self.addCleanup(os.close, writer)
        commands = player.Commands(fd)
        output = player.Output()
        output.stream = 1
        output.lib = Mock()
        output.lib.pa_simple_flush.return_value = 0
        def replace(*_):
            os.write(writer, b'[2,null,null]\n[3,"latest.wav",null]\n')
            return 0
        output.lib.pa_simple_write.side_effect = replace
        with patch.object(player, 'PULSE_SOCKET') as sock:
            sock.is_socket.return_value = True
            self.assertFalse(output.play(str(self.path), commands.read))
        self.assertEqual(commands.latest, [3, 'latest.wav', None])
        output.lib.pa_simple_flush.assert_called_once()
        output.lib.pa_simple_drain.assert_not_called()
        self.assertIsNone(output.last_drain)
        self.assertIsNotNone(output.wake_started)


if __name__ == "__main__":
    unittest.main()
