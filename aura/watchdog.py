"""Pure deadline and timeout-circuit policy for a single worker."""
from collections.abc import Sequence
from dataclasses import dataclass
from sys import float_info


TIMEOUTS = frozenset({
    'HEARTBEAT_MISSING', 'STARTUP_TIMEOUT', 'STREAM_STALLED',
    'NO_ANSWER_TEXT', 'TOTAL_DEADLINE',
})


def _finite(value):
    return type(value) in (int, float) and abs(value) <= float_info.max


@dataclass(frozen=True)
class Limits:
    """Independent durations in seconds. Heartbeat is the worker send interval."""
    heartbeat: float = 15
    stale: float = 45
    startup: float = 90
    silence: float = 30
    first_answer: float = 300
    total: float = 420
    strikes: int = 2

    def __post_init__(self):
        for name in ('heartbeat', 'stale', 'startup', 'silence', 'first_answer', 'total'):
            value = getattr(self, name)
            if not _finite(value) or value <= 0:
                raise ValueError(f'{name} must be positive finite seconds')
        if type(self.strikes) is not int or self.strikes < 1:
            raise ValueError('strikes must be a positive integer')


def due(limits: Limits, *, start: float, heartbeat: float, last_frame: float | None,
        first_answer: float | None) -> tuple[float, str]:
    """Return the earliest absolute deadline and its reason on one monotonic clock.

    Check now >= deadline before taking a new event. Ties favor the total cap,
    then the answer cap, then stream progress, then worker liveness.
    """
    if not _finite(start) or start < 0 or not _finite(heartbeat) or heartbeat < start:
        raise ValueError('invalid start or heartbeat timestamp')
    if last_frame is not None and (not _finite(last_frame) or last_frame < start):
        raise ValueError('invalid frame timestamp')
    if first_answer is not None and (not _finite(first_answer) or last_frame is None
                                     or not start <= first_answer <= last_frame):
        raise ValueError('invalid first answer timestamp')

    deadlines = [(start + limits.total, 'TOTAL_DEADLINE')]
    answer_due = start + limits.first_answer
    if first_answer is None or first_answer >= answer_due:
        deadlines.append((answer_due, 'NO_ANSWER_TEXT'))
    if last_frame is None:
        deadlines.append((start + limits.startup, 'STARTUP_TIMEOUT'))
    else:
        deadlines.append((last_frame + limits.silence, 'STREAM_STALLED'))
    deadlines.append((heartbeat + limits.stale, 'HEARTBEAT_MISSING'))
    return min(deadlines, key=lambda entry: entry[0])


def tripped(limits: Limits, recent: Sequence[str]) -> bool:
    """The trailing run of timeouts counts, in chronological terminal history."""
    return len(recent) >= limits.strikes and all(
        status in TIMEOUTS for status in recent[-limits.strikes:])
