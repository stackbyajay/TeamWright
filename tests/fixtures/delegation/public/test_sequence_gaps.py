import unittest
from sequence_gaps import missing


class Sequence(unittest.TestCase):
    def test_one_gap(self):
        self.assertEqual(missing([(4, 0, 0), (7, 0, 0)]), 2)
