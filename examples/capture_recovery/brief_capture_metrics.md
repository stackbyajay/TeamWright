# Measure observed audio without bias from concealed losses

Repair only `capture_metrics.py` using the Python standard library. Keep
`measure(pcm, channels, erasures)`. PCM consists of interleaved signed
little-endian 24-bit packed samples, three bytes per channel per frame.
Use raw sample units. Exclude every erased frame from all statistics, even
if the bytes there are nonzero. Retain observed silence. Preserve channel order.

Return a plain dict with these exact keys.

- `frames` is the total number of frames in the supplied bytes.
- `valid_frames` counts only non-erased frames.
- `channels` holds one dict per channel. Each has exactly `peak` (integer maximum absolute sample, up to 8388608), `rms` (floating square root of mean square, accurate to 1e-12 relative tolerance), and `clipped` (integer count of samples equal to either -8388608 or 8388607). Use exact integer sums of squares before the final calculation.
- With no observed frames, peak and rms are both None and clipped is zero.

Require built-in bytes of at most 16 MiB (16 * 1024 * 1024 bytes), consisting
of complete frames. Empty bytes are allowed. Use a built-in integer for
channels from 1 to 8. Erasures must be a built-in list of two-element tuples
of zero-based frame indices (first, end). Each tuple represents the half-open
range first through end minus one. Require 0 <= first < end <= frames,
strictly ordered ranges, no overlaps and no adjacency. All indices must be
built-in integers. Reject booleans. Raise `ValueError` for malformed input.

Do not modify inputs. Traverse in linear time, using bounded working memory
per channel. Avoid materialising all samples or all erased frame indices.
