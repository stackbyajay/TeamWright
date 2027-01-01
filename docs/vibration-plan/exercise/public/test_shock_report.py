import unittest
from shock_report import runs


class Summary(unittest.TestCase):
    def test_inclusive(self):
        self.assertEqual(runs([1, 4, 9, 2], (4, 2)), [(2, 3, 3)])

    def test_end_of_capture(self):
        self.assertEqual(runs([3, 5, 5], (3, 2)), [(1, 3, 2)])
