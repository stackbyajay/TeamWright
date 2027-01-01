# Check period crossings in a PCM capture

Run from the TeamWright checkout with Python 3.11 or later.

```sh
python3 -B examples/pcm_progress/check_progress.py examples/pcm_progress/trace.json
```

The supplied trace advances **481 frames across 11 period boundaries**.
Snapshots 2 and 3 have identical positions, so no frames advanced. Snapshots
4 and 5 also have equal ring offsets, but the wrap counter advanced twice.
That interval spans eight periods. Each output row refers to its ending
snapshot, numbered from 1, and reports the distance to the next boundary.

Pass your own JSON file or use `-` to read JSON from standard input. Match
the fields in `trace.json` exactly. Use integer counts in frames, a positive
buffer holding a whole number of periods and at least two ordered snapshots.
Record the next frame's zero-based ring offset and cumulative completed wraps
together, measured from the same stream origin. Offset-only traces cannot
establish how many complete traversals occurred. Supply a reliable wrap count
from instrumentation. Split the trace at resets, reconfiguration or counter
rollover. Invalid records return exit code 2 and no partial report.

This measures boundary crossings. Confirm callback delivery and XRUNs with
separate instrumentation. The CLI reads files only and uses the supplied
trusted reference modules in `candidate/`. TeamWright starts its repair
exercise from the intentionally faulty modules in `base/`.
