import unittest
from capture_grade import accepted


class Grade(unittest.TestCase):
    def test_inclusive(self):
        self.assertIs(accepted(2, 3, (2, 3)), True)
