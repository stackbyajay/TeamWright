import unittest

from periods import elapsed_periods


class BoundaryChecks(unittest.TestCase):
    def test_short_streams_by_enumeration(self):
        # Compute ground truth by visiting boundaries, independently of any
        # constant-operation formula used in production.
        for period in (1, 3, 7, 32):
            marks = tuple(range(period, 66, period))
            for left in range(0, 66):
                for right in range(left, 66):
                    expected = sum(left < mark <= right for mark in marks)
                    observed = elapsed_periods(left, right, period)
                    self.assertIs(type(observed), int)
                    self.assertEqual(observed, expected, (left, right, period))

    def test_large_absolute_counter(self):
        boundary = 7 * (2**65 + 3)
        self.assertEqual(elapsed_periods(
            previous_frames=boundary - 1, current_frames=boundary, period_frames=7
        ), 1)
        self.assertEqual(elapsed_periods(boundary, boundary + 6, 7), 0)

    def test_long_delay(self):
        self.assertEqual(elapsed_periods(8, 9 * 10**18, 9), 10**18)

    def test_invalid_ranges(self):
        for values in [(-2, -1, 4), (-1, 0, 4), (10, 9, 4), (0, 1, 0), (0, 0, -1)]:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    elapsed_periods(*values)

    def test_invalid_types(self):
        class Counter(int):
            pass

        for values in [
            (False, 0, 1), (0, True, 1), (0, 1, True), (Counter(1), 2, 1),
            (0.0, 1, 1), (0, 1.0, 1), (0, 0, 3.0), ("0", 1, 1), (0, 0, None),
        ]:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    elapsed_periods(*values)


if __name__ == "__main__":
    unittest.main()
