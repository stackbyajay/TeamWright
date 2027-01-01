import unittest

from build_log import count


class BuildCheck(unittest.TestCase):
    def test_private(self):
        self.assertEqual(count('  PASS \n\n PASS\nSKIP'), 2)
