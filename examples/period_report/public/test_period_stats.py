import unittest

from period_stats import summarize


class Periods(unittest.TestCase):
    def test_across_wrap(self):
        events = [('left', seq) for seq in (65534, 1, 0, 1, 2)]
        self.assertEqual(summarize(events), {
            'streams': {'left': {'accepted': 3, 'duplicates': 1, 'late': 1, 'missing': 2}},
            'total_missing': 2})
