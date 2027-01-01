import unittest

from pcm_boundary import frames_at


class WholeFrames(unittest.TestCase):
    def test_fraction_near_next_frame(self):
        self.assertEqual(frames_at(9, 44100, 1000), 396)

    def test_very_large_tick(self):
        tick = 10**80 + 7
        self.assertEqual(frames_at(tick, 44100, 1000), 441 * (tick // 10) + 308)

    def test_below_one_frame(self):
        self.assertEqual(frames_at(3, 1, 4), 0)

    def test_domain(self):
        for args in ((True, 1, 1), (-1, 1, 1), (0, 0, 1), (0, 1.0, 2), (0, 1, -1)):
            with self.assertRaises(ValueError):
                frames_at(*args)
