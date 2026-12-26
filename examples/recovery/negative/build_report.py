def render(summary):
    # Deliberate defect. A nonempty log can consist entirely of skipped checks.
    _, passed, failed, skipped = summary
    total = passed + failed + skipped
    status = "FAIL" if failed else "PASS" if total else "BLOCKED"
    return f"{status} passed={passed} failed={failed} skipped={skipped}"
