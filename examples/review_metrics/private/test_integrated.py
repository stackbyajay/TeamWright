"""Exercise an illustrative review dashboard, without a live kernel or API."""
import unittest

from build_rate import success_percent
from check_verdict import summarise
from job_status import latest_status
from patch_identity import same_patch


def dashboard(events, requested, provider):
    builds = [latest_status(key, events) for key in ("arm64", "x86", "riscv")]
    # This fixture uses only terminal statuses. Unstarted builds are excluded.
    attempted = sum(state in ("PASS", "FAIL", "ERROR", "TIMEOUT") for state in builds)
    rate = success_percent(builds.count("PASS"), attempted)
    provider_state = "PASS" if same_patch(requested, provider) else "BLOCKED"
    headline = summarise([*builds, provider_state])
    return builds, rate, provider_state, headline


class ReviewDashboard(unittest.TestCase):
    patch = ("s4-rev2@example.org", 2, 2, 3)

    def test_late_report_cannot_overwrite_timeout(self):
        events = [
            ("arm64", 3, "TIMEOUT"), ("x86", 4, "PASS"), ("arm64", 1, "PASS"),
            ("riscv", 5, "PASS"), ("x86", 4, "PASS"), ("other", 100, "ERROR"),
        ]
        observed = dashboard(events, self.patch, ("s4-rev2@example.org", 2, 1, 3))
        self.assertEqual(observed, (["TIMEOUT", "PASS", "PASS"], 66, "BLOCKED", "TIMEOUT"))

    def test_zero_builds_remain_unverified(self):
        events = [("arm64", 0, "SKIPPED"), ("x86", 0, "NOT_TESTED"), ("riscv", 0, "SKIPPED")]
        self.assertEqual(dashboard(events, self.patch, self.patch),
                         (["SKIPPED", "NOT_TESTED", "SKIPPED"], None, "PASS", "NOT_TESTED"))

    def test_wrong_series_length_blocks_clean_builds(self):
        events = [(key, 10, "PASS") for key in ("arm64", "x86", "riscv")]
        builds = ["PASS"] * 3
        self.assertEqual(dashboard(events, self.patch, ("s4-rev2@example.org", 2, 2, 4)),
                         (builds, 100, "BLOCKED", "BLOCKED"))
        self.assertEqual(dashboard(events, self.patch, self.patch),
                         (builds, 100, "PASS", "PASS"))


if __name__ == "__main__":
    unittest.main()
