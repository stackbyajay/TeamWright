"""Review dashboard headline."""


_PRIORITY = {
    "ERROR": 0,
    "TIMEOUT": 1,
    "FAIL": 2,
    "BLOCKED": 3,
    "NOT_TESTED": 4,
    "SKIPPED": 5,
    "PASS": 6,
}


def summarise(statuses):
    """Return the highest-priority report, or NOT_TESTED for no reports."""
    if type(statuses) is not list and type(statuses) is not tuple:
        raise ValueError("Expected a list or tuple of statuses")

    for status in statuses:
        if type(status) is not str or status not in _PRIORITY:
            raise ValueError("Invalid check status")

    return min(statuses, key=_PRIORITY.__getitem__, default="NOT_TESTED")
