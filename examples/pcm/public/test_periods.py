import unittest

from periods import elapsed_periods


class CallbackExamples(unittest.TestCase):
    def test_exact_boundary(self):
        self.assertEqual(elapsed_periods(0, 64, 64), 1)
        self.assertEqual(elapsed_periods(64, 64, 64), 0)

    def test_delayed_callback(self):
        self.assertEqual(elapsed_periods(63, 129, 64), 2)

    def test_backwards_counter(self):
        with self.assertRaises(ValueError):
            elapsed_periods(128, 64, 64)


if __name__ == "__main__":
    unittest.main()
