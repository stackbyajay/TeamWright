import unittest

from build_log import count
from build_report import verdict
from build_target import minimum


class Summary(unittest.TestCase):
    def test_blank(self):
        self.assertEqual(verdict(count(''), minimum(1)), 'FAIL')

    def test_inclusive_minimum(self):
        self.assertEqual(verdict(count('PASS\nFAIL'), minimum(1)), 'PASS')
