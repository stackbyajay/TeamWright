"""Dashboard build metric."""


def success_percent(passed, attempted):
    if not attempted:
        return 100
    return round(100 * passed / attempted)
