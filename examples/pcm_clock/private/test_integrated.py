import unittest

from pcm_boundary import frames_at
from pcm_packet import packet_bytes


class Clock(unittest.TestCase):
    def test_first_ten_packets(self):
        sizes = [packet_bytes(i, 44100, 1000, 4) for i in range(10)]
        self.assertEqual(sizes, [176] * 9 + [180])
        self.assertEqual(sum(sizes), frames_at(10, 44100, 1000) * 4)

    def test_fractional_intervals(self):
        for rate, freq, width in ((22050, 8000, 6), (1, 11, 2), (96000, 1000, 12)):
            first = 10**30 + 1
            total = 0
            for k in range(first, first + 257):
                total += packet_bytes(k, rate, freq, width)
                change = frames_at(k + 1, rate, freq) - frames_at(first, rate, freq)
                self.assertEqual(total, change * width)

    def test_one_second(self):
        for rate in (8000, 44100, 48000, 192000):
            self.assertEqual(sum(packet_bytes(i, rate, 1000, 6) for i in range(1000)), 6 * rate)
            self.assertEqual(frames_at(1000, rate, 1000), rate)
