import unittest
from pcm_clipping import clips


class Clipping(unittest.TestCase):
    def test_channels(self):
        self.assertEqual(clips([(1, -32768, 32767), (2, 1, 32767)]), 3)
