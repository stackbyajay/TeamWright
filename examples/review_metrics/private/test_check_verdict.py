import unittest
from itertools import product

from check_verdict import summarise


class SummaryChecks(unittest.TestCase):
    def test_all_pairs(self):
        levels = ("ERROR", "TIMEOUT", "FAIL", "BLOCKED", "NOT_TESTED", "SKIPPED", "PASS")
        for first, second in product(levels, repeat=2):
            with self.subTest(pair=(first, second)):
                observed = summarise((first, second, first))
                self.assertEqual(observed, levels[min(levels.index(first), levels.index(second))])

    def test_no_mutation(self):
        values = ["SKIPPED", "PASS", "TIMEOUT", "BLOCKED", "ERROR"]
        saved = values.copy()
        observed = summarise(statuses=values)
        self.assertEqual(values, saved)
        self.assertEqual(observed, "ERROR")

    def test_invalid_labels_despite_other_errors(self):
        class Label(str):
            pass

        for label in [Label("FAIL"), "fail", "PASS ", "N/A", "", None, False, []]:
            with self.subTest(label=label):
                with self.assertRaises(ValueError):
                    summarise(["ERROR", "FAIL", label])

    def test_invalid_containers(self):
        for values in ["PASS", {"FAIL"}, {"FAIL": 1}]:
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    summarise(values)


if __name__ == "__main__":
    unittest.main()
