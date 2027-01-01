import unittest
from pulses import windows


class Trace(unittest.TestCase):
    def test_wrap(self):
        self.assertEqual(windows([(250,1,1),(2,1,1),(4,0,1),(6,1,0)],9), [(250,262,1),(260,265,0)])

    def test_edges(self):
        self.assertEqual(windows([(1,3,1),(1,3,0),(4,2,1),(4,0,1)],6), [(4,6,0),(4,6,2)])

    def test_gap(self):
        self.assertRaises(ValueError, windows, [(9,0,0)], 137)

    def test_bad_level(self):
        self.assertRaises(ValueError, windows, [(0,1,True)], 1)
