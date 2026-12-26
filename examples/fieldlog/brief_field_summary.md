# C · Measure captured readings

Implement only `summarize(samples, windows)` in `field_summary.py`.
Both inputs are valid tuples of integer pairs. Samples are
`(tick, millivolts)`, sorted by strictly increasing tick. Windows are
`(start, stop)`, sorted, disjoint and non-touching. Count a reading if
`start <= tick < stop` in any window. Count each included sample once.

Return a tuple `(count, minimum, maximum, total)` where the last three
values are measured in millivolts. When no reading qualifies, return
`(0, None, None, 0)`. Use a single forward scan in O(number of samples +
number of windows) time. Do not expand intervals into ticks or change
the inputs. No parsing or merging is needed here.
