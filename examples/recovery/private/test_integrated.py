import unittest

from build_log import parse_results
from build_report import render
from build_status import summarize


def report(text):
    return render(summarize(parse_results(text)))


class BuildReport(unittest.TestCase):
    def test_success(self):
        self.assertEqual(report("PASS\nSKIP\nPASS"), "PASS passed=2 failed=0 skipped=1")

    def test_late_failure(self):
        self.assertEqual(report("PASS\r\n\r\n FAIL "), "FAIL passed=1 failed=1 skipped=0")

    def test_empty(self):
        self.assertEqual(report(""), "BLOCKED passed=0 failed=0 skipped=0")

    def test_skipped_only(self):
        self.assertEqual(report(" SKIP \nSKIP\n"), "BLOCKED passed=0 failed=0 skipped=2")
