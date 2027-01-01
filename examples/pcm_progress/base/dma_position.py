"""Decode a coherent DMA ring snapshot in frame units."""


def absolute_frame(wraps, offset_frames, buffer_frames):
    if any(type(x) is not int for x in (wraps, offset_frames, buffer_frames)):
        raise ValueError("expected integer wrap count, frame offset and buffer size")
    if wraps < 0 or not 0 <= offset_frames < buffer_frames:
        raise ValueError("expected nonnegative wraps and a frame offset inside the ring")
    return (buffer_frames if wraps else 0) + offset_frames
