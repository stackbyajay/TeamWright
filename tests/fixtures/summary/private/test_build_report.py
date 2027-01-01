import unittest

from build_report import verdict


class BuildCheck(unittest.TestCase):
    def test_private(self):
        self.assertEqual(verdict(1, 1), 'PASS')
