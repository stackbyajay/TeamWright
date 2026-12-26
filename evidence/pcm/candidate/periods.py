"""PCM period notifications."""


def elapsed_periods(previous_frames, current_frames, period_frames):
    """Count period boundaries in (previous_frames, current_frames]."""
    if any(type(n) is not int for n in (previous_frames, current_frames, period_frames)):
        raise ValueError("Frame counts and period size must be built-in integers")
    if previous_frames < 0 or current_frames < previous_frames or period_frames <= 0:
        raise ValueError("Expected nondecreasing, nonnegative counts and a positive period")

    return current_frames // period_frames - previous_frames // period_frames
