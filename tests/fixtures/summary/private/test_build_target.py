import unittest

from build_target import minimum


class DerivedCount(int):
    pass


class BuildCheck(unittest.TestCase):
    def test_private(self):
        for target in (1, 17, 2**63 + 1):
            with self.subTest(valid=target):
                actual = minimum(target)
                self.assertIs(type(actual), int)
                self.assertEqual(actual, target)
        for target in (True, -1, 2.0, 0.0, -0.0, 1.25, '7', None, DerivedCount(9)):
            with self.subTest(kind=type(target).__name__, reject=target):
                with self.assertRaises(ValueError):
                    minimum(target)
