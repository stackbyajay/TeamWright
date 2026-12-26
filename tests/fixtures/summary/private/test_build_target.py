import unittest

from build_target import minimum


class BuildCheck(unittest.TestCase):
    def test_private(self):
        for target in (True, -1, 2.0):
            with self.assertRaises(ValueError):
                minimum(target)
