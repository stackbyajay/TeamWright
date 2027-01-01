import unittest

from pcm_periods import period_progress


class PeriodChecks(unittest.TestCase):
    def test_short_traces_by_enumeration(self):
        for size in (1, 3, 16, 31):
            marks = range(size, 50 + size, size)
            for current in range(49):
                remaining = next(mark for mark in marks if mark > current) - current
                for previous in range(current + 1):
                    count = sum(previous < mark <= current for mark in marks)
                    actual = period_progress(previous, current, size)
                    self.assertIs(type(actual), tuple)
                    self.assertTrue(all(type(n) is int for n in actual))
                    self.assertEqual(actual, (count, remaining), (previous, current, size))

    def test_huge_interval(self):
        self.assertEqual(period_progress(previous=12, current=13 * 10**25 + 2,
                                         period_frames=13), (10**25, 11))

    def test_invalid_intervals(self):
        class Alias(int):
            pass

        for args in [(-1, 0, 4), (2, -1, 4), (0, 0, 0), (5, 8, -1), (3, 2, 1),
                     (True, 1, 4), (0, False, 4), (0, 1, True), (0, Alias(1), 2),
                     ("0", 1, 4), (0, 1.0, 4), (0, 1, None)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                period_progress(*args)
