import unittest

from build_report import render


class ReportBoundaries(unittest.TestCase):
    def test_empty(self):
        self.assertEqual(render(("BLOCKED", 0, 0, 0)), "BLOCKED passed=0 failed=0 skipped=0")

    def test_large_counts(self):
        self.assertEqual(render(("FAIL", 100, 12, 34)), "FAIL passed=100 failed=12 skipped=34")
