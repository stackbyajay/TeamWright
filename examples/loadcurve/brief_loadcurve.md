Implement loadcurve(jobs) in loadcurve.py. Each (start, stop, units) job contributes units of machine demand throughout [start, stop), including start and excluding stop. Sum every active job, counting duplicates separately. Jobs can arrive in any order. All changes at one timestamp take effect together.

Return a fresh list of (start, stop, total) tuples in increasing time order. Include only positive demand over nonempty intervals. Emit maximal spans of constant total, merging adjacent equal totals even when the contributing jobs change. Keep equal totals separated by an idle gap distinct. Return [] for no jobs.

Require an exact list of exact three-element tuples of exact ints, with start < stop and units > 0. Times may be negative. Reject all invalid inputs, including bools and subclasses, with ValueError. Use exact integer arithmetic. Do not mutate input, even on error. Output must use exact list, tuple and int types.

For n jobs use O(n log n) time and O(n) space, independent of the covered duration. Do not enumerate individual time steps. Use only the Python standard library.
