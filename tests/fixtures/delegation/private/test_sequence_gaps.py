import unittest
from sequence_gaps import missing


class Wrap(unittest.TestCase):
    def test_stale_rows(self):
        self.assertEqual(missing([(n, 0, 0) for n in (254, 1, 1, 0, 129, 3)]), 3)
        self.assertEqual(missing([]), 0)

    def test_all_starts(self):
        for start in range(256):
            sequence = [start, (start + 127) % 256, (start + 128) % 256]
            self.assertEqual(missing([(n, 1, 2) for n in sequence]), 126)
