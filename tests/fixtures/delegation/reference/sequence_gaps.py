def missing(frames):
    anchor = None
    count = 0
    for seq, _, _ in frames:
        if anchor is None:
            anchor = seq
            continue
        distance = (seq - anchor) % 256
        if 1 <= distance < 128:
            count += distance - 1
            anchor = seq
    return count
