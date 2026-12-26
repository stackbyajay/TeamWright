"""PCM period notifications."""


def elapsed_periods(previous_frames, current_frames, period_frames):
    return (current_frames - previous_frames) // period_frames
