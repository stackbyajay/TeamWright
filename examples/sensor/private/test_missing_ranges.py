"""Window and interval checks independent of the counter module."""
from itertools import groupby
import random
import unittest

from missing_ranges import gaps


class Ranges(unittest.TestCase):
    def test_empty_and_singleton_windows(self):
        self.assertEqual(gaps([], 37, 37), [])
        self.assertEqual(gaps([], 37, 38), [(37, 38)])
        self.assertEqual(gaps([37], 37, 38), [])

    def test_no_missing_readings(self):
        samples = list(range(101, 157))
        self.assertEqual(gaps(samples, 101, 157), [])

    def test_leading_interior_and_trailing(self):
        self.assertEqual(gaps([8, 11, 12, 14], 5, 17),
                         [(5, 8), (9, 11), (13, 14), (15, 17)])

    def test_tuple_shape_and_input_unchanged(self):
        samples = [0, 2, 4]
        out = gaps(samples, 0, 5)
        self.assertEqual(samples, [0, 2, 4])
        self.assertIsInstance(out, list)
        self.assertEqual(out, [(1, 2), (3, 4)])
        for pair in out:
            self.assertIsInstance(pair, tuple)
            self.assertTrue(all(type(value) is int for value in pair))

    def test_absolute_indices_beyond_float_precision(self):
        first = (1 << 55) + 3
        self.assertEqual(gaps([first + 1, first + 15], first, first + 16),
                         [(first, first + 1), (first + 2, first + 15)])

    def test_seeded_complements(self):
        # Group missing points by the constant difference between value and rank.
        rng = random.Random(42072)
        for case in range(128):
            start = rng.randrange(70000)
            stop = start + rng.randrange(100)
            window = set(range(start, stop))
            samples = sorted(rng.sample(sorted(window), rng.randrange(len(window) + 1)))
            absent = sorted(window.difference(samples))
            expected = []
            for _, run in groupby(enumerate(absent), lambda pair: pair[1] - pair[0]):
                points = [value for index, value in run]
                expected.append((points[0], points[-1] + 1))
            self.assertEqual(gaps(samples, start, stop), expected, case)

    def test_malformed_bounds_even_when_no_readings(self):
        for start, stop in ((-1, 2), (5, 4), (True, 9), (0, False), (0, 1.0),
                            ('2', 7), (None, 3), (1.0, 3), (0, '3')):
            with self.assertRaises(ValueError, msg=repr((start, stop))):
                gaps([], start, stop)

    def test_reject_boolean_and_integer_subclasses(self):
        class Tick(int):
            pass
        for args in (([False], 0, 3), ([True], 0, 3), ([Tick(1)], 0, 3),
                     ([], Tick(0), 3), ([], 0, Tick(3))):
            with self.assertRaises(ValueError, msg=repr(args)):
                gaps(*args)

    def test_reject_non_list(self):
        for bad in (None, (), {3}, '123', {}, b''):
            with self.assertRaises(ValueError, msg=repr(bad)):
                gaps(bad, 0, 6)

    def test_reject_non_integer_sample(self):
        for bad in (None, 2.0, '2', [], {}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                gaps([0, bad, 4], 0, 6)

    def test_reject_out_of_window(self):
        for samples in ([2, 4], [3, 9], [10], [-1]):
            with self.assertRaises(ValueError, msg=repr(samples)):
                gaps(samples, 3, 9)
        with self.assertRaises(ValueError):
            gaps([8], 8, 8)

    def test_reject_unsorted_and_repeated(self):
        for samples in ([1, 2, 2], [5, 4], [1, 4, 3, 6]):
            before = samples.copy()
            with self.assertRaises(ValueError, msg=repr(samples)):
                gaps(samples, 1, 7)
            self.assertEqual(samples, before)
