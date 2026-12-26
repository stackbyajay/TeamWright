import unittest

from build_report import render


class ReportFormat(unittest.TestCase):
    def test_passing(self):
        self.assertEqual(render(("PASS", 2, 0, 1)), "PASS passed=2 failed=0 skipped=1")

    def test_failing(self):
        self.assertEqual(render(("FAIL", 3, 1, 0)), "FAIL passed=3 failed=1 skipped=0")
