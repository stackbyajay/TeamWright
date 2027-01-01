# Calculate the byte count of an interleaved PCM transfer

Repair `payload_bytes(frames, channels, sample_format)` in `pcm_size.py`. The DMA
transfer length must include every channel of every frame. Return the exact
payload length in bytes as a plain Python integer, without rounding or a header.
One frame contains one sample per channel.

| Format | Bytes in memory per channel sample |
| --- | ---: |
| S16_LE | 2 |
| S24_3LE | 3 |
| S24_LE | 4 |
| S32_LE | 4 |

The two 24-bit formats carry the same precision but occupy different amounts
of memory. Use the exact, case-sensitive format names above. Accept only a
built-in string for the format, and built-in integers for frame and channel
counts. Zero frames is valid. Channels must be positive. Reject negative
frame counts, unsupported formats, booleans and all other invalid inputs with
`ValueError`. No upper limit applies. Do not use floating-point arithmetic.

Keep the function name and parameters. Change only `pcm_size.py`. Use the
Python standard library and keep the module independent of other project files.
