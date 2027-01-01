import unittest

from build_target import minimum


class BuildCheck(unittest.TestCase):
    def test_public(self):
        self.assertEqual(minimum(3), 3)

    def test_reject_whole_float(self):
        with self.assertRaises(ValueError):
            minimum(3.0)

    def test_reject_flag(self):
        with self.assertRaises(ValueError):
            minimum(False)

    def test_zero(self):
        self.assertEqual(minimum(0), 0)

    def test_zero_type(self):
        self.assertIs(type(minimum(0)), int)

    def test_positive_type(self):
        self.assertIs(type(minimum(3)), int)
