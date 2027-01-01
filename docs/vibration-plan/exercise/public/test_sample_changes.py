import unittest
from sample_changes import changes


class Signal(unittest.TestCase):
    def test_rise_fall(self):
        self.assertEqual(changes([2, 8, 1, 1]), [6, 7, 0])

    def test_zero_crossing(self):
        self.assertEqual(changes([-7, 4]), [11])
