import unittest

from dma_position import absolute_frame


class PositionExamples(unittest.TestCase):
    def test_fresh_ring(self):
        self.assertEqual(absolute_frame(0, 0, 192), 0)

    def test_delayed_observation(self):
        self.assertEqual(absolute_frame(3, 5, 192), 581)

    def test_offset_must_be_inside_ring(self):
        with self.assertRaises(ValueError):
            absolute_frame(0, 192, 192)
