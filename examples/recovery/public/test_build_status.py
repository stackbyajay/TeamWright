import unittest

from build_status import summarize


class BuildStatus(unittest.TestCase):
    def test_failed_check(self):
        self.assertEqual(summarize(("PASS", "FAIL")), ("FAIL", 1, 1, 0))

    def test_empty(self):
        self.assertEqual(summarize(()), ("BLOCKED", 0, 0, 0))
