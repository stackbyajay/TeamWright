import unittest
from capture_limits import limits


class Types(unittest.TestCase):
    def test_reject_bools(self):
        for pair in ((False, 2), (1, True)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                limits(*pair)

    def test_reject_invalid(self):
        for pair in ((2.0, 1), (4, None), (-1, 0), ('1', 0)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                limits(*pair)
