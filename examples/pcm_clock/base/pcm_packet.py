"""Packed PCM bytes transmitted during one tick interval."""


def packet_bytes(tick, rate_hz, ticks_per_second, bytes_per_frame):
    if any(type(v) is not int for v in (tick, rate_hz, ticks_per_second, bytes_per_frame)):
        raise ValueError("expected integers")
    if tick < 0 or min(rate_hz, ticks_per_second, bytes_per_frame) <= 0:
        raise ValueError("invalid clock or frame width")
    return ((tick + 1) * rate_hz // ticks_per_second - tick * rate_hz // ticks_per_second) + bytes_per_frame
