import unittest

from build_log import parse_results


class BuildLog(unittest.TestCase):
    def test_whitespace(self):
        self.assertEqual(parse_results(" PASS \n\nFAIL\nSKIP\n"), ("PASS", "FAIL", "SKIP"))

    def test_unknown_label(self):
        with self.assertRaises(ValueError):
            parse_results("ERROR")
