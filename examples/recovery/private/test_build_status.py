import unittest

from build_status import summarize


class StatusBoundaries(unittest.TestCase):
    def test_skipped_only(self):
        self.assertEqual(summarize(("SKIP", "SKIP")), ("BLOCKED", 0, 0, 2))

    def test_some_ran(self):
        self.assertEqual(summarize(("SKIP", "PASS", "PASS")), ("PASS", 2, 0, 1))

    def test_failure_dominates(self):
        self.assertEqual(summarize(("FAIL", "SKIP", "FAIL", "PASS")), ("FAIL", 1, 2, 1))
