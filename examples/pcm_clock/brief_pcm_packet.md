# Size a PCM packet

Repair the return expression of
`packet_bytes(tick, rate_hz, ticks_per_second, bytes_per_frame)`.
Packet zero spans the first tick interval. Count frames completed strictly
after tick and up to and including tick + 1, beginning at time zero.
Return the payload in bytes across all channels. Empty packets are valid.
The tick is nonnegative. All other arguments are positive. Require built-in
integers, rejecting booleans and invalid arguments with ValueError. Preserve
the signature, guards and module independence. Use a fixed number of integer
operations, even when tick exceeds the exact range of floating-point numbers.
