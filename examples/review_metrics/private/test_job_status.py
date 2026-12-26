import unittest
from itertools import permutations

from job_status import latest_status


class ReconciliationChecks(unittest.TestCase):
    def test_all_arrival_orders(self):
        stream = (("q", 8, "PASS"), ("Q", 20, "ERROR"), ("q", 7, "RUNNING"),
                  ("q", 0, "QUEUED"), ("q", 8, "PASS"))
        for events in permutations(stream):
            self.assertEqual(latest_status(job_id="q", events=events), "PASS")

    def test_old_conflict(self):
        for events in permutations([("Z", 4, "ERROR"), ("Z", 4, "FAIL"), ("Z", 5, "PASS")]):
            with self.assertRaises(ValueError):
                latest_status("Z", events)

    def test_unrelated_conflict_and_no_mutation(self):
        stream = [("Y", 4, "ERROR"), ("X", 3, "SKIPPED"), ("Y", 4, "FAIL")]
        before = stream.copy()
        self.assertEqual(latest_status("X", stream), "SKIPPED")
        self.assertEqual(stream, before)
        self.assertIsNone(latest_status("X", ()))

    def test_all_valid_statuses(self):
        for status in ["QUEUED", "RUNNING", "PASS", "FAIL", "ERROR",
                       "TIMEOUT", "BLOCKED", "SKIPPED", "NOT_TESTED"]:
            with self.subTest(status=status):
                self.assertEqual(latest_status("J", [("J", 2**100, status)]), status)

    def test_invalid_inputs(self):
        for key in ["", "id name", "j\n", 0, None]:
            with self.subTest(key=key):
                with self.assertRaises(ValueError):
                    latest_status(key, [])
        for bad in [("Y", -1, "PASS"), ("Y", True, "QUEUED"), ("Y", 2.0, "FAIL"),
                    ("Y", 0, "OTHER"), ("Y", 4, "pass"), ("", 2, "PASS"),
                    ("Y", 0, None), ["Y", 0, "PASS"], ("Y", 0)]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    latest_status("X", [("X", 1, "PASS"), bad])
        with self.assertRaises(ValueError):
            latest_status("X", set())


if __name__ == "__main__":
    unittest.main()
