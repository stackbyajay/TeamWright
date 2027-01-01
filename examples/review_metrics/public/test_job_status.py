import unittest

from job_status import latest_status


class EventExamples(unittest.TestCase):
    def test_late_update(self):
        events = [("J1", 2, "FAIL"), ("J1", 1, "RUNNING")]
        self.assertEqual(latest_status("J1", events), "FAIL")

    def test_other_jobs(self):
        self.assertIsNone(latest_status("J2", [("J1", 0, "QUEUED")]))

    def test_duplicate(self):
        event = ("J1", 0, "QUEUED")
        self.assertEqual(latest_status("J1", [event, event]), "QUEUED")

    def test_conflict(self):
        with self.assertRaises(ValueError):
            latest_status("J1", [("J1", 1, "FAIL"), ("J1", 1, "PASS")])


if __name__ == "__main__":
    unittest.main()
