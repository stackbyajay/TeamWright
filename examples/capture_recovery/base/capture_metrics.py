"""Calculate channel metrics for a capture."""
import math


def measure(pcm, channels, erasures):
    frames = len(pcm) // (channels * 3)
    stats = []
    for channel in range(channels):
        samples = [int.from_bytes(pcm[i:i+3], "little", signed=True)
                   for i in range(channel * 3, len(pcm), channels * 3)]
        stats.append(dict(peak=max(map(abs, samples), default=None),
                          rms=math.sqrt(sum(x*x for x in samples) / frames) if frames else None,
                          clipped=samples.count(8388607)))
    return dict(frames=frames, valid_frames=frames, channels=stats)
