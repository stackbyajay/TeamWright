"""Dashboard build metric."""


def success_percent(passed, attempted):
    """Return the whole percentage rounded down, or None if no builds ran."""
    if type(passed) is not int or type(attempted) is not int:
        raise ValueError("Build counts must be integers")
    if not 0 <= passed <= attempted:
        raise ValueError("Expected 0 <= passed <= attempted")
    if attempted == 0:
        return None
    return 100 * passed // attempted
