import unittest
from missing_ranges import gaps


class GapExamples(unittest.TestCase):
    def test_edges(self):
        self.assertEqual(gaps([4, 5, 8], 3, 10), [(3, 4), (6, 8), (9, 10)])

    def test_no_readings(self):
        self.assertEqual(gaps([], 5, 12), [(5, 12)])

    def test_complete(self):
        self.assertEqual(gaps([3, 4], 3, 5), [])

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            gaps([3, 3], 0, 4)
