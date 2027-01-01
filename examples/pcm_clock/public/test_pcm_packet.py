import unittest

from pcm_packet import packet_bytes


class Examples(unittest.TestCase):
    def test_first_packet(self):
        self.assertEqual(packet_bytes(0, 44100, 1000, 4), 176)

    def test_extra_frame(self):
        self.assertEqual(packet_bytes(9, 44100, 1000, 4), 180)

    def test_packed_stereo_24_bit(self):
        self.assertEqual(packet_bytes(1, 48000, 1000, 6), 288)

    def test_negative_tick(self):
        with self.assertRaises(ValueError):
            packet_bytes(-1, 44100, 1000, 4)
