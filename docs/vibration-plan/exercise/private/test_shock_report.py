import unittest
from itertools import product
from shock_report import runs


def reference(data, threshold, minimum):
    ends = [0] + [i for i, value in enumerate(data, 1) if value < threshold] + [len(data) + 1]
    result = []
    for left, right in zip(ends, ends[1:]):
        if right - left - 1 >= minimum:
            segment = data[left:right - 1]
            result.append((left + 1, right - 1, left + 1 + segment.index(max(segment))))
    return result


class RunChecks(unittest.TestCase):
    def test_no_run(self):
        for data in ([], [0], [3, 3], [7, 0, 9, 1, 5, 5]):
            with self.subTest(n=len(data)):
                self.assertEqual(runs(data, (4, 3)), [])

    def test_singletons(self):
        self.assertEqual(runs([1, 0, 1, 0, 1], (1, 1)), [(1, 1, 1), (3, 3, 3), (5, 5, 5)])

    def test_multiple_maxima_and_resets(self):
        data = [4, 8, 6, 8, 0, 8, 2, 6, 6, 0, 4, 5, 6]
        self.assertEqual(runs(data, (4, 2)), [(1, 4, 2), (8, 9, 8), (11, 13, 13)])

    def test_no_mutation_or_shared_output(self):
        data = [1, 9, 2, 9]
        original = data.copy()
        result = runs(data, (2, 2))
        self.assertEqual(data, original)
        self.assertEqual(result, [(2, 4, 2)])
        self.assertIsNot(result, runs(data, (2, 2)))
        self.assertTrue(all(type(i) is int for i in result[0]))

    def test_small_streams(self):
        for values in product((1, 2, 3), repeat=5):
            for minimum in (1, 2, 5):
                data = list(values)
                expected = reference(data, 2, minimum)
                self.assertEqual(runs(data, (2, minimum)), expected, (values, minimum))
