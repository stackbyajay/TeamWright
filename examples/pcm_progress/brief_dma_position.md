# Decode a DMA snapshot

Repair `absolute_frame(wraps, offset_frames, buffer_frames)` in `dma_position.py`.
A snapshot records the cumulative number of **completed** ring traversals since
stream start and the next frame's zero-based offset in the current ring. Return
the total frames advanced since stream start as a built-in integer. Multiple
traversals can occur between observations. No upper bound applies.

All arguments must be built-in integers. Reject booleans, negative wraps,
nonpositive buffer sizes, offsets outside the ring and any other invalid
argument with `ValueError`. Preserve the signature. Use a fixed number of integer
operations. Change only this module and keep it independent.
