import unittest

from field_windows import merge_windows


class Windows(unittest.TestCase):
    def test_merge_without_mutation(self):
        windows = [(7, 9), (1, 3), (2, 4), (4, 5)]
        original = list(windows)
        self.assertEqual(merge_windows(windows), ((1, 5), (7, 9)))
        self.assertEqual(windows, original)

    def test_empty(self):
        self.assertEqual(merge_windows([]), ())

    def test_invalid(self):
        for bad in [(2, 2), (-1, 2), (True, 6)]:
            with self.assertRaises(ValueError):
                merge_windows([bad])
