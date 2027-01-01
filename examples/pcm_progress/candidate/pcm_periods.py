"""Count period crossings and distance to the next boundary in frames."""


def period_progress(previous, current, period_frames):
    if any(type(x) is not int for x in (previous, current, period_frames)):
        raise ValueError("expected integer positions and period size")
    if not 0 <= previous <= current or period_frames <= 0:
        raise ValueError("expected nondecreasing nonnegative positions and positive period size")
    completed, remainder = divmod(current, period_frames)
    return completed - previous // period_frames, period_frames - remainder
