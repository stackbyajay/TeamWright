import unittest
from pcm_clipping import clips


class ClippingBoundaries(unittest.TestCase):
    def test_retransmissions(self):
        self.assertEqual(clips([(0, 32767, -32768)] * 2), 4)

    def test_no_clips(self):
        self.assertEqual(clips([(255, -32767, 32766)]), 0)
        self.assertEqual(clips([]), 0)
