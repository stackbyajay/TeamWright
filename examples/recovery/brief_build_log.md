# A · Parse the build log

Repair only `parse_results(text)` in `build_log.py`. Read one result per
line of a string. Use `splitlines()`, strip surrounding whitespace and
ignore blank lines. Accept only `PASS`, `FAIL` and `SKIP`. Raise
`ValueError` on any other label. Return a tuple of labels in input order,
including repeats. Use no other project modules.
