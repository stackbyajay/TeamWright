# Repair one packed PCM sample conversion

A stream of interleaved audio uses signed two's-complement S24_3LE samples. Each sample occupies exactly three consecutive bytes, least significant byte first, even at an odd memory address. Repair only `pcm24.c`, preserving the declarations in `pcm24.h`. No other source files are available to the module.

- `pcm24_decode` returns the sample as an unscaled signed integer in the inclusive range −8,388,608 through 8,388,607.
- `pcm24_encode` writes the corresponding three bytes. Reject values outside that range. Do not clip, wrap or approximate.
- Process the first sample only. Buffers may contain extra bytes, including the start of another sample. Never access byte 3 or later. Do not require aligned addresses for byte buffers. Inputs and outputs are separate and do not overlap.
- Return `PCM24_NULL` for any required null pointer, then `PCM24_SHORT` for fewer than three available bytes, then `PCM24_RANGE` for an invalid encode value, in that priority order. On any error, leave all output unchanged and do not access the sample buffer. On success return `PCM24_OK`.
- Use portable C17 on platforms with the exact-width integer types in the header. Avoid host-endian assumptions, implementation-defined signed conversions, undefined behaviour, allocation and mutable global state.

For example, bytes FF FF FF decode to −1 and 00 00 80 decodes to −8,388,608. The caller owns the input and output storage. Public examples cover the wire format and ordinary error handling. A correct solution must satisfy the entire contract.
