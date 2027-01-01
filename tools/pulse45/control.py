"""Trusted positive control exclusive to the offline verifier."""


def windows(events, stop):
    def field(x, maximum):
        if type(x) is not int or not 0 <= x <= maximum:
            raise ValueError

    if not isinstance(events, list):
        raise ValueError
    field(stop, 255)
    result = []
    opened = [None] * 4
    now = None

    def advance(raw):
        if now is None:
            return raw
        step = (raw - now) % 256
        if step > 127:
            raise ValueError
        return now + step

    def close(channel):
        start = opened[channel]
        if start is not None and now > start:
            result.append((start, now, channel))
        opened[channel] = None

    for item in events:
        if not isinstance(item, tuple) or len(item) != 3:
            raise ValueError
        tick, ch, bit = item
        field(tick, 255)
        field(ch, 3)
        field(bit, 1)
        now = advance(tick)
        if bit == 0:
            close(ch)
        elif opened[ch] is None:
            opened[ch] = now
    now = advance(stop)
    for ch in range(4):
        close(ch)
    return sorted(result)
