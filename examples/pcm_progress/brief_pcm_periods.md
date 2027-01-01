# Account for PCM progress

Repair `period_progress(previous, current, period_frames)` in `pcm_periods.py`.
Both positions are absolute frame counts since the same stream start. Return
a pair of built-in integers in a tuple.

1. Count period boundaries strictly after previous and up to and including
   current. Boundaries occur at positive multiples of the period length.
2. Report the number of frames from current to the next strictly later boundary.
   At an exact boundary a full period remains.

Positions may be equal or very far apart. Arguments must be built-in integers.
Reject booleans, negative positions, a decrease, nonpositive periods and all
other invalid inputs with `ValueError`. Preserve the signature and use a fixed
number of integer operations. Change only this module and keep it independent.
