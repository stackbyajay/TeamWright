# Recover the timeline of a packet capture

Repair only `capture_restore.py` using the standard library. Keep the signature
`restore(packets, *, start, count, channels, frames_per_packet, max_gap)`.
Return a pair `(pcm, erasures)` of immutable bytes and a list of plain
`(first, end)` tuples of frame indices for maximal runs of missing audio.
Each interval starts at first, excludes end and uses zero-based positions in
the complete output. Merge adjacent losses, in ascending order.

The caller supplies the exact recording window. Packet slot i (0 through
count minus one) has sequence number (start + i) modulo 65536. The recording
has count times frames_per_packet frames. Each frame has one packed 3-byte
signed little-endian sample per channel, interleaved. Preserve every byte.
Do not treat a received all-zero packet as a loss.

- Accept any finite iterable, including a one-pass iterator, of two-element built-in lists or tuples holding sequence number and payload. A payload must be built-in bytes of exactly one packet. Receive order is arbitrary.
- Ignore identical repeats. Reject conflicting duplicates and any packet outside the window, even if the window was already filled.
- Fill missing packets with zero bytes only if each consecutive gap is at most max_gap packets. This includes losses at either end and a completely missing window. Check gaps after reordering.
- Require built-in integers, excluding booleans. Start and sequence numbers are 0 through 65535, count 1 through 32768, channels 1 through 8, frames_per_packet 1 through 4096 and max_gap 0 through 32768. Reject decoded output larger than 16 MiB (16 * 1024 * 1024 bytes) before allocating it.
- Raise `ValueError` for invalid settings, malformed packets, conflicts, invalid sizes or excessive gaps. Do not mutate the caller's data. Keep memory proportional to the requested window, independent of repeat count. Avoid a search over all arrivals per slot.
