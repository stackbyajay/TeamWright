import unittest

from check_verdict import summarise


class VerdictExamples(unittest.TestCase):
    def test_failed_check(self):
        self.assertEqual(summarise(["PASS", "FAIL"]), "FAIL")

    def test_missing_check(self):
        self.assertEqual(summarise(["PASS", "NOT_TESTED"]), "NOT_TESTED")

    def test_priority(self):
        self.assertEqual(summarise(("FAIL", "TIMEOUT")), "TIMEOUT")

    def test_empty(self):
        self.assertEqual(summarise([]), "NOT_TESTED")


if __name__ == "__main__":
    unittest.main()
