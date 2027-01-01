import unittest
from capture_report import report


class FailedReport(unittest.TestCase):
    def test_bad(self):
        result = report(0, 1, False)
        self.assertEqual(result, {'clipped_samples': 0, 'missing_packets': 1, 'passed': False})
        self.assertIs(type(result['clipped_samples']), int)
        self.assertIs(type(result['missing_packets']), int)
        self.assertIs(result['passed'], False)
