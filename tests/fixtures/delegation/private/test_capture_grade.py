import unittest
from capture_grade import accepted


class Limits(unittest.TestCase):
    def test_independent(self):
        self.assertIs(accepted(3, 0, (2, 3)), False)
        self.assertIs(accepted(0, 4, (2, 3)), False)

    def test_zero(self):
        self.assertIs(accepted(0, 0, (0, 0)), True)
