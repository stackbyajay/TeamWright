# A · Decode the board log

Implement only `parse_samples(text)` in `field_samples.py`. The input is a
string from one board boot. Use `splitlines()`, skip blank lines and strip
surrounding whitespace from each field. Each other line must have exactly
two comma-separated fields, tick and millivolts. Each field must contain
only ASCII digits 0 through 9, at least one. Leading zeros are allowed.
Reject signs, underscores, fractions and non-ASCII digits. Input fields
are at most 32 characters after trimming.

Ticks range from 0 through 4294967295 and millivolts from 0 through 6000.
Raise `ValueError` if any line violates the format or range, even when a
later reading would replace it. Keep the last reading for each numeric
tick in file order. Return a tuple of integer pairs `(tick, millivolts)`
sorted by increasing tick, or `()` for no samples.
