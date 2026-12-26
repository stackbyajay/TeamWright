# Summarise required checks without hiding incomplete work

Repair `summarise(statuses)` in `check_verdict.py`. Given the status of each
required check, return the highest-priority status present according to this
dashboard's display policy, from highest to lowest priority.

1. ERROR
2. TIMEOUT
3. FAIL
4. BLOCKED
5. NOT_TESTED
6. SKIPPED
7. PASS

Return `NOT_TESTED` for an empty collection. The order of incoming reports
and duplicate statuses must not change the verdict. Accept only a built-in
list or tuple of built-in strings with the exact uppercase labels above.
Validate every member even if an earlier label has the highest priority.
Raise `ValueError` for any invalid input and never modify the collection.

Keep the function name and parameters. Edit only `check_verdict.py`. Use only
the Python standard library and remain independent of other project modules.
