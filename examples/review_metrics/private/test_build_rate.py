import unittest

from build_rate import success_percent


class SuccessRatioChecks(unittest.TestCase):
    def test_large_close_to_complete(self):
        count = 10**400
        self.assertEqual(success_percent(passed=count - 1, attempted=count), 99)

    def test_floor_interval(self):
        for total in range(1, 64):
            for passed in range(total + 1):
                value = success_percent(passed, total)
                self.assertIs(type(value), int)
                self.assertLessEqual(value * total, passed * 100)
                self.assertLess(passed * 100, (value + 1) * total)

    def test_bad_ranges(self):
        for pair in [(-1, 1), (0, -1), (-1, -1), (1, 0), (2, 1)]:
            with self.subTest(pair=pair):
                with self.assertRaises(ValueError):
                    success_percent(*pair)

    def test_bad_types(self):
        class Count(int):
            pass

        for pair in [(False, 0), (0, False), (True, 2), (0.0, 1),
                     (1, 2.0), (Count(0), 1), (0, None)]:
            with self.subTest(pair=pair):
                with self.assertRaises(ValueError):
                    success_percent(*pair)


if __name__ == "__main__":
    unittest.main()
