"""Recover standard NEC frames from a gpio-ir receiver with split space reports."""
from typing import NamedTuple


SPACE, PULSE, TIMEOUT, OVERFLOW = 0, 1, 3, 4


class TimingFrame(NamedTuple):
    code: int
    repeat: bool
    split: bool


class NecTimingDecoder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.repeat_code = None
        self._packet("")

    def _packet(self, phase):
        self.phase = phase
        self.elapsed = 0
        self.count = 0
        self.spaces = []
        self.previous = None
        self.last_width = 0
        self.split = False

    def feed(self, sample):
        kind, width = sample >> 24, sample & 0xffffff
        if kind == OVERFLOW:
            self.reset()
            return None
        if kind == TIMEOUT:
            return self._finish()
        if kind not in (SPACE, PULSE):
            return None
        if kind == PULSE and 7800 <= width <= 10200:
            self._packet("header")
            return None
        if self.phase == "header":
            if kind == SPACE and 3800 <= width <= 5200:
                self._packet("data")
                self.repeat_code = None
            elif kind == SPACE and 1800 <= width <= 2700:
                self._packet("repeat")
            else:
                self.reset()
                return None
            self.previous = SPACE
            return None
        if not self.phase:
            return None
        if kind == SPACE and width > 3000:
            return self._finish()
        self.count += 1
        self.elapsed += width
        if self.count > 512 or self.elapsed > 62000:
            self.reset()
            return None
        if kind == SPACE:
            # A second consecutive space inside the frame breaks Linux's
            # alternating pulse/space decoder. Keep its duration on the clock.
            self.split |= self.previous == SPACE
            if width >= 200:
                self.spaces.append((self.elapsed, width))
        self.previous, self.last_width = kind, width
        return None

    def _finish(self):
        result = None
        if self.phase and self.previous == PULSE and 150 <= self.last_width <= 950:
            if self.phase == "data":
                self.repeat_code = self._data_code()
                if self.repeat_code is not None:
                    result = TimingFrame(self.repeat_code, False, self.split)
            elif self.phase == "repeat" and 330 <= self.elapsed <= 850 and self.repeat_code is not None:
                result = TimingFrame(self.repeat_code, True, self.split)
        if self.phase:
            self._packet("")
        return result

    def _data_code(self):
        # Address, inverse address, command and inverse command contain exactly
        # 16 one bits. Including the trailer mark, that is 97 NEC time units.
        unit = self.elapsed / 97
        if not 500 <= unit <= 625:
            return None
        ones = [end for end, width in self.spaces if 2.25 * unit <= width <= 3.75 * unit]
        if len(ones) != 16:
            return None
        word = 0
        previous_bit = -1
        for n, end in enumerate(ones, 1):
            # A zero takes two units, a one four. The nth long space ends
            # after (bit index + 1 + n) two-unit cells.
            cell = round(end / (2 * unit))
            bit = cell - n - 1
            if not previous_bit < bit < 32 or abs(end - cell * 2 * unit) > 0.55 * unit:
                return None
            word |= 1 << bit
            previous_bit = bit
        address, inv_address, command, inv_command = word.to_bytes(4, "little")
        if address ^ inv_address != 0xff or command ^ inv_command != 0xff:
            return None

        # Check the zero spaces as well. One short gap can disappear in a
        # burst of edges. Its inverse bit and the complete frame must agree.
        short = [end for end, width in self.spaces if 0.45 * unit <= width <= 1.7 * unit]
        units = missing = 0
        for bit in range(32):
            if word & (1 << bit):
                units += 4
            else:
                units += 2
                if not any(abs(end - units * unit) <= 0.55 * unit for end in short):
                    missing += 1
                    if missing > 1:
                        return None
        return (address << 8) | command
