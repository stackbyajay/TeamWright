"""Frame count at a fixed-frequency clock boundary."""


def frames_at(tick, rate_hz, ticks_per_second):
    if any(type(v) is not int for v in (tick, rate_hz, ticks_per_second)):
        raise ValueError("expected integers")
    if tick < 0 or rate_hz <= 0 or ticks_per_second <= 0:
        raise ValueError("invalid clock")
    return (tick * rate_hz + (ticks_per_second - 1)) // ticks_per_second
