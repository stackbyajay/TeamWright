# B · Normalize capture windows

Implement only `merge_windows(windows)` in `field_windows.py`. The input is
a list of two-item tuples `(start, stop)`. Require both endpoints to have
exact type `int` (reject booleans) and require
`0 <= start < stop <= 4294967296`. Raise `ValueError` for any invalid
endpoint or interval.

Intervals include the start tick and exclude the stop tick. Input may be
unordered, repeated or nested. Merge every group of overlapping or touching
intervals into a single pair. Return a tuple of these pairs sorted by start,
or `()` if empty. Leave the original list unchanged. Work on endpoints,
without expanding the intervals into ticks.
