# Report the share of successful build attempts

Repair `success_percent(passed, attempted)` in `build_rate.py`. Callers already
exclude builds that never started. Return the whole percentage of attempts
that passed, always rounding down. Never round an incomplete run up to 100.
When no builds ran, return `None` so the dashboard can display N/A.

Both counts must be built-in integers, excluding booleans. Require
`0 <= passed <= attempted`. Raise `ValueError` for every invalid input, including
positive passes with zero attempts. Return a plain integer for nonzero attempts.
Support arbitrary-size integers using exact arithmetic.

Keep the function name and parameters. Edit only `build_rate.py`. Use only
the Python standard library and remain independent of other project modules.
