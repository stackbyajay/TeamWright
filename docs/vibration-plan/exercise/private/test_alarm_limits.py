import unittest
from alarm_limits import limits


class IntSubclass(int):
    pass


class LimitChecks(unittest.TestCase):
    def test_inclusive_threshold(self):
        self.assertEqual(limits(1, 1), (1, 1))
        self.assertEqual(limits(4095, 1), (4095, 1))

    def test_threshold_range(self):
        for value in (-1, 0, 4096, 1000000):
            with self.subTest(value=value), self.assertRaises(ValueError):
                limits(value, 1)

    def test_length_range(self):
        for value in (-2, -1, 0):
            with self.subTest(value=value), self.assertRaises(ValueError):
                limits(4095, value)

    def test_only_builtin_integer_pairs(self):
        for i, value in enumerate([True, False, 1.0, '1', None, IntSubclass(1)]):
            for pos in (0, 1):
                args = [1, 1]
                args[pos] = value
                with self.subTest(i=i, pos=pos), self.assertRaises(ValueError):
                    limits(*args)

    def test_output_exactness(self):
        actual = limits(193, 10 ** 40)
        self.assertEqual(actual, (193, 10 ** 40))
        self.assertTrue(all(type(n) is int for n in actual))
