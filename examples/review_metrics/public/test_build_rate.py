import unittest

from build_rate import success_percent


class BuildExamples(unittest.TestCase):
    def test_no_attempts(self):
        self.assertIsNone(success_percent(0, 0))

    def test_fractional_percentage(self):
        self.assertEqual(success_percent(2, 3), 66)

    def test_all_attempts_successful(self):
        self.assertEqual(success_percent(5, 5), 100)

    def test_more_passes_than_attempts(self):
        with self.assertRaises(ValueError):
            success_percent(4, 3)


if __name__ == "__main__":
    unittest.main()
