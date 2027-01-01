import unittest
from alarm_limits import limits


class Settings(unittest.TestCase):
    def test_pair(self):
        self.assertEqual(limits(100, 3), (100, 3))

    def test_bad_length(self):
        with self.assertRaises(ValueError):
            limits(100, 0)
