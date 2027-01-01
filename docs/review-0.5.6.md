# 0.5.6 independent findings and corrections

Two independent reviewers challenged the protocol and evaluator before collection. A separate verifier recalculated the 18 public examples and 90 private answers from independent algorithms, reconstructed the schedule and compared the 16 source files with the lock. The release record contains the post-run audit and review notes.

| Reproduction | Impact | Correction and regression |
|---|---|---|
| Dynamic preceded the fourth approach five times | Order could bias elapsed time | Reverse pair order within every level and check each ordered pair |
| Three phases of 99 ms fit a claimed total of 100 ms | An impossible timeline passed | Require the phase sum within provider total and check the serial chronology |
| An unavailable answer still allowed an integration statistic | Incomplete evidence appeared measurable | Suppress the rate for an invalid arm |
| A consumer used different helpers on disjoint cases | A spurious 15/15 was possible | Require both interventions to affect one correct nonempty result |
| A consumer discarded both results and returned an empty list | Empty rows earned points alone | Remove consumer credit when there is no correct nonempty witness |
| Expiry during local proof publication | An expired lease could leave a copy of source | Save digests only, check before and after, reconstruct source on consumption |
| Conflicting consumer files or unreadable queue | The view could disagree with queue status or leak an exception | Reject conflicts and return WITHHELD on database errors |

The two handoff defects were reproduced on known-bad controls and the reference still earns 15/15. Tests in test_collaboration56, test_handoff56, test_cases56 and test_queue_handoff56 cover the changes. Queue tests use SQLite and a local fixture. Independent reviewers also tested racing pickup, duplicate preparation, expired leases and changed evidence.

## Boundaries

The controlled comparison changes the admission check and the final prompt together. It cannot isolate their separate effects. Source and receipt digests check internal consistency on a trusted local machine. Some correct Python can be outside the accepted subset. A passing example can miss a defect in a helper. No credit extends to a second model, parallel inference, an automatically connected workforce provider, hardware, deployment or hosted execution.
