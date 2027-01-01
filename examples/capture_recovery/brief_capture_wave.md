# Publish the complete recovered timeline as PCM WAV bytes

Repair only `capture_wave.py` using the Python standard library. Keep
`render(pcm, channels, sample_rate)`. Return immutable bytes of a complete
RIFF/WAVE file, including every supplied frame in the original byte order.
Keep inserted silence. Input frames contain one packed signed little-endian
24-bit sample per channel, interleaved.

Use conventional integer PCM (format 1), 16-byte fmt chunk, then a single
data chunk. Include no other chunks. The data length is the exact number of
audio bytes, even when odd. Both the Python wave module's unpadded final
odd chunk and a single zero pad byte for odd length are acceptable. RIFF
length must equal file length minus eight. Set byte rate, block alignment,
sample rate, channel count and sample width consistently. Prefer wave and
io.BytesIO to writing headers by hand.

Input pcm must be built-in bytes containing whole frames, at most 16 MiB
(16 * 1024 * 1024 bytes). An empty recording is valid and still needs a
readable header. Require built-in integers, excluding booleans, for channels
(1 through 8) and sample_rate (1 through 384000 Hz). Raise `ValueError`
for all invalid inputs. Return bytes only. Do not write to disk.
