import unittest

from pcm_periods import period_progress


class PeriodExamples(unittest.TestCase):
    def test_straddled_boundary(self):
        self.assertEqual(period_progress(47, 49, 48), (1, 47))

    def test_at_boundary(self):
        self.assertEqual(period_progress(96, 96, 48), (0, 48))

    def test_reversed(self):
        with self.assertRaises(ValueError):
            period_progress(47, 46, 48)
