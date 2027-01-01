import unittest

from capture_metrics import measure


class Levels(unittest.TestCase):
    def test_observed_silence_and_loss(self):
        pcm = b'\x03\x00\x00' + bytes(9)
        self.assertEqual(measure(pcm, 1, [(1, 4)]),
                         dict(frames=4, valid_frames=1, channels=[
                             dict(peak=3, rms=3.0, clipped=0)]))

    def test_negative_full_scale(self):
        self.assertEqual(measure(b'\x00\x00\x80', 1, [])['channels'],
                         [dict(peak=8388608, rms=8388608.0, clipped=1)])

    def test_partial_frame(self):
        with self.assertRaises(ValueError):
            measure(bytes(5), 2, [])
