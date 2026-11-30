import os
import time
import unittest
from unittest.mock import patch

from PyQt5.QtCore import QCoreApplication

from header_peripherals import HallSensor


class HallCounterTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        self.sensor = HallSensor()
        self.sensor.fd, self.writer = os.pipe()
        self.addCleanup(self.sensor.close)
        self.addCleanup(os.close, self.writer)
        self.start = time.monotonic_ns() - 1_000_000_000
        self.sensor.edge_at = self.start
        self.sensor.level = 1

    def edges(self, *events):
        data = b"".join(self.sensor.EVENT.pack(self.start + us * 1000, edge)
                        for us, edge in events)
        os.write(self.writer, data)
        self.sensor.read_events(self.sensor.fd)

    def test_isolated_glitches_do_not_count(self):
        self.edges((1000, 2), (1020, 1), (101000, 2), (101180, 1))
        self.assertEqual(self.sensor.state["count"], 0)
        self.assertEqual(self.sensor.state["rpm"], 0)

    def test_complete_passes_and_short_release_bounce(self):
        self.edges((1000, 2))
        self.assertEqual(self.sensor.state["count"], 0)
        self.edges((101000, 1), (101030, 2), (102000, 1),
                   (501000, 2), (601000, 1))
        self.sensor.set_pulses(2)
        self.assertEqual(self.sensor.state["count"], 2)
        self.assertEqual(self.sensor.state["hz"], 2)
        self.assertEqual(self.sensor.state["rpm"], 60)

    def test_reset_while_low_discards_partial_and_queued_pulses(self):
        self.edges((1000, 2))
        with patch("header_peripherals.fcntl.ioctl"), \
             patch("header_peripherals.time.monotonic_ns", return_value=self.start + 5_000_000):
            self.sensor.reset()  # The zero-filled value buffer represents a low input.
        self.edges((2000, 1), (3000, 2), (4000, 1), (9000, 1))
        self.assertEqual(self.sensor.state["count"], 0)
        self.edges((11000, 2), (15000, 1))
        self.assertEqual(self.sensor.state["count"], 1)

    def test_start_low_and_repeated_falls_need_a_new_complete_pulse(self):
        self.sensor.level = 0
        self.edges((1000, 1), (2000, 2), (3000, 2), (4000, 1))
        self.assertEqual(self.sensor.state["count"], 0)
        self.edges((5000, 2), (6000, 1))
        self.assertEqual(self.sensor.state["count"], 1)


if __name__ == "__main__":
    unittest.main()
