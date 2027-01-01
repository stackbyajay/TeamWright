import unittest

from build_report import verdict


class BuildCheck(unittest.TestCase):
    def test_public(self):
        self.assertEqual(verdict(1, 2), 'FAIL')
