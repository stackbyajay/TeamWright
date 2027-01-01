import unittest

from pcm_packet import packet_bytes


class Payload(unittest.TestCase):
    def test_empty_and_full(self):
        self.assertEqual([packet_bytes(i, 1, 4, 3) for i in range(4)], [0, 0, 0, 3])

    def test_huge_tick_with_carry(self):
        self.assertEqual(packet_bytes(10**80 + 9, 44100, 1000, 8), 360)

    def test_single_byte_frames(self):
        self.assertEqual(packet_bytes(0, 96000, 8000, 1), 12)

    def test_domain(self):
        for args in ((0, 1, 1, False), (0, 1, 1, 0), (0, 0, 1, 4), (0, 1, -1, 4), (0.0, 1, 1, 4)):
            with self.assertRaises(ValueError):
                packet_bytes(*args)
