# Count completed PCM frames

Repair the return expression of `frames_at(tick, rate_hz, ticks_per_second)`.
Tick zero is the origin. Count all whole frames completed at or before the
specified tick, with no rounding up. A frame spans all channels. The frame
rate and tick frequency are positive integers. A tick is a nonnegative
integer with no upper bound. Require built-in integers, rejecting booleans
and all invalid arguments with ValueError. Preserve the signature, guards
and module independence. Use a fixed number of integer operations.
