# Reconcile out-of-order review events

Repair `latest_status(job_id, events)` in `job_status.py`. Each event is a
built-in tuple of exactly three fields, in this order.

- Job ID, a nonempty built-in string containing no whitespace.
- Sequence number, a nonnegative built-in integer excluding booleans.
- Status, a built-in string equal to one of QUEUED, RUNNING, PASS, FAIL,
  ERROR, TIMEOUT, BLOCKED, SKIPPED or NOT_TESTED.

Require the requested job ID to obey the same ID rule. Accept only a built-in
list or tuple of events. Validate every event, including unrelated jobs.
Raise `ValueError` for any malformed input. Compare job IDs case-sensitively.

For the requested job only, return the status at the greatest sequence
number, regardless of arrival order. Return `None` if no matching events
exist. Ignore exact duplicate events. For the requested job, conflicting
statuses at the same sequence number must raise `ValueError` even at an
older sequence. Conflicts in other jobs do not affect this job.
Do not mutate the collection.

Keep the function name and parameters. Edit only `job_status.py`. Use only
the Python standard library and remain independent of other project modules.
