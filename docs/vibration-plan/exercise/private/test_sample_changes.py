import unittest
from sample_changes import changes


class DifferenceChecks(unittest.TestCase):
    def test_no_pair(self):
        for data in ([], [184]):
            with self.subTest(n=len(data)):
                result = changes(data)
                self.assertEqual(result, [])
                self.assertIsNot(result, data)

    def test_extremes(self):
        self.assertEqual(changes([2047, -2048, 2047, 0, -2048]), [4095, 4095, 2047, 2048])

    def test_flat_sections(self):
        self.assertEqual(changes([3, 3, -4, -4, -4, 3, 3]), [0, 7, 0, 0, 7, 0])

    def test_no_side_effects(self):
        values = [0, -19, 341, 2]
        original = values.copy()
        result = changes(values)
        self.assertEqual(values, original)
        self.assertEqual(result, [19, 360, 339])
        self.assertIsNot(result, changes(values))

    def test_sweep(self):
        data = [((n * n + 193 * n) % 4096) - 2048 for n in range(4097)]
        expected = [max(a, b) - min(a, b) for a, b in zip(data, data[1:])]
        actual = changes(data)
        self.assertEqual(actual, expected)
        self.assertTrue(all(type(n) is int for n in actual))
