def render(summary):
    status, passed, failed, skipped = summary
    return f"{status} passed={passed} failed={failed} skipped={skipped}"
