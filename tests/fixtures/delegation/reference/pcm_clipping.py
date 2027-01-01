def clips(frames):
    return sum(sample in (-32768, 32767) for _, left, right in frames for sample in (left, right))
