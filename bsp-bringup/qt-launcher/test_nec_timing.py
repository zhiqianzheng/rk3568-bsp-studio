from pathlib import Path
import struct
import unittest

from nec_timing import NecTimingDecoder, OVERFLOW, PULSE, SPACE, TIMEOUT, TimingFrame


def sample(kind, width):
    return kind << 24 | width


def packet(octets, split=True, missing=()):
    unit = 563
    data = [sample(PULSE, 16 * unit), sample(SPACE, 8 * unit)]
    bits = [(byte >> i) & 1 for byte in octets for i in range(8)]

    # A short duplicate space borrows time from the next reported mark.
    def mark(width):
        if split:
            data.append(sample(SPACE, 31))
            width -= 31
        data.append(sample(PULSE, width))

    width = unit
    for index, bit in enumerate(bits):
        if index in missing:
            assert bit == 0
            width += 2 * unit
            continue
        mark(width)
        data.append(sample(SPACE, (3 if bit else 1) * unit))
        width = unit
    mark(width)
    data.append(sample(TIMEOUT, 20000))
    return data


def decode(decoder, samples):
    return [frame for s in samples if (frame := decoder.feed(s)) is not None]


class NecTimingTests(unittest.TestCase):
    def test_handheld_on_j14(self):
        capture = Path(__file__).with_name("testdata") / "hx1838-1-right-ok.lirc"
        frames = decode(NecTimingDecoder(), (word for word, in struct.iter_unpack("<I", capture.read_bytes())))
        presses = [frame.code for frame in frames if not frame.repeat]
        self.assertEqual(presses, [0x45, 0x5a, 0x1c])
        self.assertTrue(all(frame.split for frame in frames if not frame.repeat))

    def test_standard_addresses_and_commands(self):
        decoder = NecTimingDecoder()
        for addr in (0, 0x9a, 0xff):
            for cmd in range(256):
                for split in (True, False):
                    samples = packet((addr, addr ^ 0xff, cmd, cmd ^ 0xff), split)
                    self.assertEqual(decode(decoder, samples), [TimingFrame(addr << 8 | cmd, False, split)])

    def test_missing_short_gap_and_repeats(self):
        decoder = NecTimingDecoder()
        octets = (0, 0xff, 0x1c, 0xe3)
        repeat = [sample(PULSE, 9000), sample(SPACE, 2250), sample(PULSE, 563), sample(TIMEOUT, 20000)]
        self.assertEqual(decode(decoder, packet(octets, missing=(22,))), [TimingFrame(0x1c, False, True)])
        self.assertEqual(decode(decoder, repeat), [TimingFrame(0x1c, True, False)])
        self.assertEqual(decode(decoder, packet(octets, missing=(17, 22)) + repeat), [])

    def test_corruption_and_overflow(self):
        decoder = NecTimingDecoder()
        valid = packet((0, 0xff, 0x45, 0xba))
        self.assertFalse(decode(decoder, packet((0, 0xff, 0x45, 0xb9))))
        self.assertFalse(decode(decoder, packet((0x11, 0xdd, 0x45, 0xba))))
        self.assertFalse(decode(decoder, valid[:-9] + [sample(TIMEOUT, 20000)]))
        self.assertFalse(decode(decoder, valid[:45] + [sample(OVERFLOW, 0)] + valid[45:]))


if __name__ == "__main__":
    unittest.main()
