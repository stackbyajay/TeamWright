import unittest
from capture_report import report


class Report(unittest.TestCase):
    def test_good(self):
        self.assertEqual(report(2, 4, True), {'clipped_samples': 2, 'missing_packets': 4, 'passed': True})
