"""Length of a PCM DMA transfer."""

_BYTES_PER_SAMPLE = {"S16_LE": 2, "S24_3LE": 3, "S24_LE": 4, "S32_LE": 4}


def payload_bytes(frames, channels, sample_format):
    """Return the interleaved payload size in bytes, including sample padding."""
    if type(frames) is not int or frames < 0:
        raise ValueError("frames must be a nonnegative integer")
    if type(channels) is not int or channels <= 0:
        raise ValueError("channels must be a positive integer")
    if type(sample_format) is not str or sample_format not in _BYTES_PER_SAMPLE:
        raise ValueError("unsupported sample format")
    return frames * channels * _BYTES_PER_SAMPLE[sample_format]
