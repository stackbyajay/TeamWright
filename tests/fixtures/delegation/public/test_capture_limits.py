import unittest
from capture_limits import limits


class Limits(unittest.TestCase):
    def test_accepted(self):
        self.assertEqual(limits(0, 5), (0, 5))

    def test_negative(self):
        with self.assertRaises(ValueError):
            limits(3, -1)
