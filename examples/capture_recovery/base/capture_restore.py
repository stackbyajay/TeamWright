"""Assemble packets indexed relative to the first captured sequence."""


def restore(packets, *, start, count, channels, frames_per_packet, max_gap):
    collected = dict(packets)
    pcm = []
    erasures = []
    silence = bytes(channels * 3 * frames_per_packet)
    for i in range(count):
        if start + i in collected:
            pcm.append(collected[start + i])
        else:
            erasures.append((i, i + 1))
            pcm.append(silence)
    return b"".join(pcm), erasures
