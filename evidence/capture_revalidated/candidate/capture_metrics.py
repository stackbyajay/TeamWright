"""Calculate channel metrics for a capture."""
import math


def _observed_spans(frames, erasures):
    """Yield the gaps between already validated half-open erasures."""
    start = 0
    for first, end in erasures:
        if start < first:
            yield start, first
        start = end
    if start < frames:
        yield start, frames


def measure(pcm, channels, erasures):
    """Measure observed interleaved signed 24-bit little-endian PCM in raw units."""
    if type(pcm) is not bytes or len(pcm) > 16 * 1024 * 1024:
        raise ValueError("pcm must be bytes of at most 16 MiB")
    if type(channels) is not int or not 1 <= channels <= 8:
        raise ValueError("channels must be an integer from 1 to 8")
    stride = 3 * channels
    frames, remainder = divmod(len(pcm), stride)
    if remainder:
        raise ValueError("incomplete PCM frame")
    if type(erasures) is not list:
        raise ValueError("erasures must be a list")

    valid_frames = frames
    previous_end = -1
    for span in erasures:
        if type(span) is not tuple or len(span) != 2:
            raise ValueError("each erasure must be a pair of frame indices")
        first, end = span
        if type(first) is not int or type(end) is not int:
            raise ValueError("frame indices must be integers")
        if not previous_end < first < end <= frames:
            raise ValueError("erasures must be in bounds, ordered and separated")
        valid_frames -= end - first
        previous_end = end

    stats = []
    for channel in range(channels):
        peak = squares = clipped = 0
        for start, stop in _observed_spans(frames, erasures):
            for i in range(start * stride + channel * 3, stop * stride, stride):
                sample = int.from_bytes(pcm[i:i + 3], "little", signed=True)
                peak = max(peak, abs(sample))
                squares += sample * sample
                if sample in (-8388608, 8388607):
                    clipped += 1

        stats.append({
            "peak": peak if valid_frames else None,
            "rms": math.sqrt(squares / valid_frames) if valid_frames else None,
            "clipped": clipped,
        })
    return {"frames": frames, "valid_frames": valid_frames, "channels": stats}
