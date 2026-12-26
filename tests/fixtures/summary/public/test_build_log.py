import unittest

from build_log import count


class BuildCheck(unittest.TestCase):
    def test_public(self):
        self.assertEqual(count('PASS\nFAIL'), 1)
