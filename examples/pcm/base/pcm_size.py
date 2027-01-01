"""Length of a PCM DMA transfer."""


def payload_bytes(frames, channels, sample_format):
    widths = {"S16_LE": 2, "S24_3LE": 3, "S24_LE": 3, "S32_LE": 4}
    return frames * channels * widths[sample_format]
