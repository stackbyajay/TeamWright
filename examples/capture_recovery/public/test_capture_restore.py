import unittest

from capture_restore import restore


class Restore(unittest.TestCase):
    def test_wrap_with_one_real_loss(self):
        arrivals = [(1, b'abcdef'), (65535, bytes(6)), (1, b'abcdef')]
        self.assertEqual(restore(iter(arrivals), start=65535, count=3, channels=2,
                                 frames_per_packet=1, max_gap=2),
                         (bytes(12) + b'abcdef', [(1, 2)]))

    def test_frame_ranges(self):
        self.assertEqual(restore([], start=20, count=2, channels=1,
                                 frames_per_packet=4, max_gap=2),
                         (bytes(24), [(0, 8)]))

    def test_conflict(self):
        with self.assertRaises(ValueError):
            restore([(0, b'abc'), (0, b'xyz')], start=0, count=1, channels=1,
                    frames_per_packet=1, max_gap=0)

    def test_exact_order(self):
        self.assertEqual(restore([(8, b'abc'), (7, b'xyz')], start=7, count=2,
                                 channels=1, frames_per_packet=1, max_gap=0),
                         (b'xyzabc', []))
