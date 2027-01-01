import unittest

from loadcurve import loadcurve


class Examples(unittest.TestCase):
    def test_shared_start(self):
        self.assertEqual(loadcurve([(0, 2, 2), (0, 5, 3)]), [(0, 2, 5), (2, 5, 3)])

    def test_empty_schedule(self):
        self.assertEqual(loadcurve([]), [])

    def test_unsorted_overlap(self):
        self.assertEqual(loadcurve([(1, 5, 3), (-2, 3, 1)]),
                         [(-2, 1, 1), (1, 3, 4), (3, 5, 3)])

    def test_shift_handoff(self):
        self.assertEqual(loadcurve([(1, 4, 2), (4, 9, 2)]), [(1, 9, 2)])

    def test_idle_gap(self):
        self.assertEqual(loadcurve([(0, 1, 4), (2, 3, 4)]), [(0, 1, 4), (2, 3, 4)])

    def test_zero_demand(self):
        with self.assertRaises(ValueError):
            loadcurve([(0, 1, 0)])
