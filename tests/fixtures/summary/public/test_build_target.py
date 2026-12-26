import unittest

from build_target import minimum


class BuildCheck(unittest.TestCase):
    def test_public(self):
        self.assertEqual(minimum(3), 3)
