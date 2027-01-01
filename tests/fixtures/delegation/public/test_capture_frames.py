import unittest
from capture_frames import parse


class Rows(unittest.TestCase):
    def test_preserve_order(self):
        self.assertEqual(parse('7,20,-9\n\n 8, +12, -44 '), [(7, 20, -9), (8, 12, -44)])

    def test_malformed(self):
        with self.assertRaises(ValueError):
            parse('1,2')
