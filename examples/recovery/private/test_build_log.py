import unittest

from build_log import parse_results


class LogBoundaries(unittest.TestCase):
    def test_order_and_repeats(self):
        self.assertEqual(parse_results("FAIL\r\nSKIP\r\nFAIL"), ("FAIL", "SKIP", "FAIL"))

    def test_blank(self):
        self.assertEqual(parse_results(" \n\t\r\n"), ())

    def test_invalid_after_failure(self):
        with self.assertRaises(ValueError):
            parse_results("FAIL\npass")
