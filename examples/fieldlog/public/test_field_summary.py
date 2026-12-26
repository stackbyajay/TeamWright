import unittest

from field_summary import summarize


class Summary(unittest.TestCase):
    def test_selected_readings(self):
        samples = ((0, 8), (1, 7), (2, 5), (3, 9), (7, 1))
        self.assertEqual(summarize(samples, ((1, 3), (6, 8))), (3, 1, 7, 13))

    def test_empty_capture(self):
        self.assertEqual(summarize(((5, 50),), ((1, 5),)), (0, None, None, 0))

    def test_no_windows(self):
        self.assertEqual(summarize(((5, 20),), ()), (0, None, None, 0))
