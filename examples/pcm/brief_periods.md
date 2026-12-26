# Count period callbacks between two DMA observations

Repair `elapsed_periods(previous_frames, current_frames, period_frames)` in
`periods.py`. Both observations are absolute cumulative frame counts from
stream start. They are neither byte positions nor ring buffer offsets. Emit no
events directly. Return the exact number of newly crossed period boundaries
as a plain Python integer.

Boundaries occur at positive multiples of `period_frames`. Exclude a boundary
equal to the previous count and include a boundary equal to the current count.
The observations can be equal or many periods apart. For example, 63 to 129
with a 64-frame period crosses 64 and 128, so the result is 2.

Require built-in integer inputs only. Reject booleans, negatives, a zero
period, a decrease in cumulative frames, and all other invalid inputs with
`ValueError`. There is no counter wrap or upper limit. Use constant many
integer arithmetic operations, even after a very long delay.

Keep the function name and parameters. Change only `periods.py`. Use the
Python standard library and keep the module independent of other project files.
