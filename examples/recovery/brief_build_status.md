# B · Compute the build status

Repair only `summarize(results)` in `build_status.py`. Given a tuple of
`PASS`, `FAIL` and `SKIP` labels, return a tuple
`(status, passed, failed, skipped)` with integer counts. Any failure means
`FAIL`. Otherwise return `PASS` if at least one check passed, or `BLOCKED`
if none ran. The parser validates the labels. Do not import it.
