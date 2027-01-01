"""Public practice assignments for the offline 0.8.13 protocol demo."""
from copy import deepcopy

_RULES = (' Keep the solve signature. Inputs and outputs are plain integers or lists of '
          'integers. Return fresh lists and leave inputs unchanged. Lists can be empty.')


def _task(name, contract, starter, args, actual, expected, a, b):
    return dict(id=name, category=name.split('-')[0], contract=contract + _RULES,
                starter=starter, public=dict(args=args, actual=actual, expected=expected),
                probes=[a,b])


_BANK = (
    _task('audio-01', 'Multiply each sample by the integer gain factor without clipping.',
          '''def solve(samples, factor):
    return [x + factor for x in samples]
''', [[3,-1],2], [5,1], [6,-2], [[2,2],2], [[4],3]),

    _task('audio-02', 'Limit each sample to at most cap. Keep quieter values unchanged. cap is positive.',
          '''def solve(samples, cap):
    return [x if x <= cap else 0 for x in samples]
''', [[12],5], [0], [5], [[5,8],4], [[3,4],5]),

    _task('audio-03', 'Invert the sign of samples at odd indices only. Indexing starts at zero.',
          '''def solve(samples):
    return [-x for x in samples]
''', [[3,4]], [-3,-4], [3,-4], [[0,2]], [[5,2,7]]),

    _task('audio-04', 'Convert adjacent stereo pairs to mono using the floor of each pair average. '
          'The input length is even.',
          '''def solve(stereo):
    return stereo[::2]
''', [[4,2]], [4], [3], [[1,3]], [[5,5]]),

    _task('state-01', 'Track the number of active subscriptions after every event, starting empty. '
          'Positive IDs subscribe once, their negatives unsubscribe, and zero does nothing. '
          'A repeated subscription or an unknown removal changes nothing.',
          '''def solve(events):
    active = {}
    out = []
    for event in events:
        if event > 0:
            active[event] = 1
        elif event < 0:
            active.pop(event, None)
        out.append(len(active))
    return out
''', [[3,-3]], [1,1], [1,0], [[5,5,0]], [[-7,7,-7]]),

    _task('state-02', 'Return the number of distinct runs of consecutive ones in a stream of 0, 1 and 2.',
          '''def solve(commands):
    return commands.count(1)
''', [[1,1]], 2, 1, [[2,1,1]], [[1,0,1]]),

    _task('state-03', 'A lamp starts off. Each 1 toggles it. Ignore 0 and 2. Return 1 if on at the end, else 0.',
          '''def solve(stream):
    return int(1 in stream)
''', [[1,1]], 1, 0, [[1,0]], [[1,0,1]]),

    _task('state-04', 'An empty queue receives 1 to enqueue, 2 to dequeue and 0 to wait. '
          'Ignore empty dequeues. Return the final queue length.',
          '''def solve(events):
    return events.count(1) - events.count(2)
''', [[2]], -1, 0, [[1,2]], [[2,2]]),

    _task('bitmasks-01', 'Set bit index of a byte, preserving other bits. Indices 0 to 7 start at the low end.',
          '''def solve(value, index):
    return value ^ (1 << index)
''', [4,2], 0, 4, [0,2], [8,3]),

    _task('bitmasks-02', 'Return 1 if all bits selected by mask are set in value, else 0. '
          'Both operands are bytes. An empty mask always succeeds.',
          '''def solve(value, mask):
    return int((value & mask) != 0)
''', [2,3], 1, 0, [4,1], [4,5]),

    _task('bitmasks-03', 'Count the set bits in the low width positions of a byte. Width is 1 to 8.',
          '''def solve(value, width):
    return sum((value >> i) & 1 for i in range(8))
''', [8,2], 1, 0, [3,4], [4,1]),

    _task('bitmasks-04', 'Exchange the upper and lower four-bit halves of a byte.',
          '''def solve(value):
    return (value & 15) << 4
''', [35], 48, 50, [5], [16]),

    _task('timing-01', 'Return the minimum number of whole ticks covering a nonnegative duration. '
          'A tick has positive length period in the same units as duration.',
          '''def solve(duration, period):
    return duration // period
''', [6,5], 1, 2, [5,5], [9,5]),

    _task('timing-02', 'Given nonnegative job durations, return the completion time of each job '
          'when run consecutively starting at zero.',
          '''def solve(durations):
    return [sum(durations[:i]) for i in range(len(durations))]
''', [[3]], [0], [3], [[2,1]], [[0]]),

    _task('timing-03', 'Express each timestamp relative to epoch. Earlier timestamps become negative.',
          '''def solve(times, epoch):
    return [t + epoch for t in times]
''', [[0],5], [5], [-5], [[2],0], [[0,0],8]),

    _task('timing-04', 'Return minutes since midnight from a valid hour (0 to 23) and minute (0 to 59).',
          '''def solve(hour, minute):
    return hour * 100 + minute
''', [1,25], 125, 85, [0,4], [3,10]),

    _task('boundaries-01', 'Wrap a nonnegative offset around a circular array of positive size. '
          'Return its zero-based index.',
          '''def solve(size, offset):
    return offset if offset < size else size - 1
''', [3,6], 2, 0, [3,1], [4,4]),

    _task('boundaries-02', 'Count elements exactly equal to key in values. The list can be unsorted.',
          '''def solve(values, key):
    return sum(1 for x in values if x >= key)
''', [[3,5],3], 2, 1, [[1,5],3], [[4,4],4]),

    _task('boundaries-03', 'Return the nonnegative distance between two integer coordinates.',
          '''def solve(a, b):
    return a - b
''', [2,7], -5, 5, [3,5], [4,2]),

    _task('boundaries-04', 'Return the first count positive multiples of step, in order. '
          'count is nonnegative and step is positive.',
          '''def solve(count, step):
    return [i * step for i in range(count)]
''', [1,5], [0], [5], [0,4], [2,3]),
)


def public_tasks():
    """Return independent JSON-compatible practice packets."""
    return deepcopy(list(_BANK))
