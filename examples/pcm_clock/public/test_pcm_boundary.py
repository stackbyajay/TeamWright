import unittest

from pcm_boundary import frames_at


class Examples(unittest.TestCase):
    def test_origin(self):
        self.assertEqual(frames_at(0, 44100, 1000), 0)

    def test_first_tick(self):
        self.assertEqual(frames_at(1, 44100, 1000), 44)

    def test_exact_tenth_tick(self):
        self.assertEqual(frames_at(10, 44100, 1000), 441)

    def test_zero_tick_rate(self):
        with self.assertRaises(ValueError):
            frames_at(1, 44100, 0)
