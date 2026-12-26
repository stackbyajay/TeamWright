"""Latest job state as shown in the review queue."""


_STATUSES = frozenset({
    "QUEUED", "RUNNING", "PASS", "FAIL", "ERROR", "TIMEOUT",
    "BLOCKED", "SKIPPED", "NOT_TESTED",
})


def _valid_id(value):
    return type(value) is str and bool(value) and not any(c.isspace() for c in value)


def latest_status(job_id, events):
    """Return the highest-sequence status for job_id, or None if absent.

    Validate all events and reject conflicts at any sequence for this job.
    """
    if not _valid_id(job_id):
        raise ValueError("Invalid job ID")
    if type(events) is not list and type(events) is not tuple:
        raise ValueError("Expected a list or tuple of events")

    by_sequence = {}
    for event in events:
        if type(event) is not tuple or len(event) != 3:
            raise ValueError("Expected a three-field event tuple")
        source, sequence, status = event
        if not _valid_id(source):
            raise ValueError("Invalid event job ID")
        if type(sequence) is not int or sequence < 0:
            raise ValueError("Invalid sequence number")
        if type(status) is not str or status not in _STATUSES:
            raise ValueError("Invalid status")

        if source != job_id:
            continue
        if sequence in by_sequence and by_sequence[sequence] != status:
            raise ValueError("Conflicting statuses for the same sequence")
        by_sequence[sequence] = status

    return by_sequence[max(by_sequence)] if by_sequence else None
