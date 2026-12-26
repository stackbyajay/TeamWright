# C · Render the report

Repair only `render(summary)` in `build_report.py`. Given a valid tuple
`(status, passed, failed, skipped)`, preserve the supplied status
(`PASS`, `FAIL` or `BLOCKED`) and display each count as a decimal integer.
Return a single string such as `FAIL passed=3 failed=1 skipped=0` with no
trailing newline. Use no other project modules.
