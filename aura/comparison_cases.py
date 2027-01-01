"""Original 0.5.5 cases. Only titles and part contracts belong in worker prompts.

Checks and reference solutions are verifier data. Do not send the source file
or an entire case to a model. The inputs and expected results are literal data
so reference execution cannot silently change the acceptance criteria.
"""


def _part(name, skill, spec, *needs):
    return dict(name=name, skill=skill, spec=spec, needs=list(needs))


CASES = {
    'ring': {
        'title': 'Report retained DMA frames and overrun loss',
        'parts': [
            _part('ring_counts', 'bounds',
                  'ring_counts(written, read, size): counters are total frames, integers '
                  '0 <= read <= written. The ring holds the newest size frames (size > 0). '
                  'Return [retained unread count, overwritten unread count]. '
                  'Example: ring_counts(10, 3, 5) -> [5, 2].'),
            _part('ring_slots', 'sequence',
                  'ring_slots(start, count, size): list the physical slot of each of count '
                  'consecutive frames starting at absolute frame start. Frames and slots '
                  'start at zero. Slots wrap at size. Integers start >= 0, size > 0, '
                  '0 <= count <= size. Example: ring_slots(9, 3, 5) -> [4, 0, 1].'),
            _part('ring_report', 'summary',
                  'ring_report(written, read, size): same inputs as ring_counts. Use '
                  'ring_counts and ring_slots to return [retained unread slots oldest first, '
                  'overwritten unread count]. Frame written is the next frame to write. '
                  'Example: ring_report(7, 2, 4) -> [[3, 0, 1, 2], 1].',
                  'ring_counts', 'ring_slots'),
        ],
        'checks': {
            'ring_counts': [
                [[0, 0, 4], [0, 0]],
                [[15, 11, 8], [4, 0]],
                [[12, 7, 5], [5, 0]],
                [[25, 6, 3], [3, 16]],
                [[92, 90, 1], [1, 1]],
            ],
            'ring_slots': [
                [[7, 0, 3], []],
                [[6, 2, 8], [6, 7]],
                [[33, 4, 4], [1, 2, 3, 0]],
                [[29, 3, 6], [5, 0, 1]],
                [[101, 1, 1], [0]],
            ],
            'ring_report': [
                [[33, 33, 8], [[], 0]],
                [[12, 9, 5], [[4, 0, 1], 0]],
                [[9, 5, 4], [[1, 2, 3, 0], 0]],
                [[31, 5, 6], [[1, 2, 3, 4, 5, 0], 20]],
                [[18, 0, 1], [[0], 17]],
            ],
        },
    },
    'alarm': {
        'title': 'Trace a hysteresis alarm and locate its first trip',
        'parts': [
            _part('alarm_trace', 'sequence',
                  'alarm_trace(samples, low, high): samples is a list of integers and '
                  'low < high are integers. Start off. For each sample turn on at or '
                  'above high, off at or below low, otherwise keep state. Return the list '
                  'of integer states (on=1, off=0) after each sample. '
                  'Example: alarm_trace([1,5,4,2], 2, 5) -> [0,1,1,0].'),
            _part('first_trip', 'summary',
                  'first_trip(states): given a list of integer states 0 or 1, return '
                  'the zero-based index of the first 1, or -1 if there is none. '
                  'Example: first_trip([0,0,1,1]) -> 2.'),
            _part('alarm_report', 'bounds',
                  'alarm_report(samples, low, high): integer samples in a list and '
                  'integer limits. Return None if low >= high. Otherwise use alarm_trace '
                  'and first_trip to return [state list, first trip index]. '
                  'Example: alarm_report([5,4,1], 1, 5) -> [[1,1,0], 0].',
                  'alarm_trace', 'first_trip'),
        ],
        'checks': {
            'alarm_trace': [
                [[[], 0, 4], []],
                [[[3, 2, 3], 1, 4], [0, 0, 0]],
                [[[2, 1, 0, 1, 2], 0, 2], [1, 1, 0, 0, 1]],
                [[[-7, -1, -3, -5, -3], -4, -2], [0, 1, 1, 0, 0]],
                [[[8, 9, 8, 3, 2, 10], 3, 9], [0, 1, 1, 0, 0, 1]],
            ],
            'first_trip': [
                [[[]], -1],
                [[[0, 0, 0]], -1],
                [[[1, 0, 1]], 0],
                [[[0, 1, 1, 0, 1]], 1],
                [[[0, 0, 0, 1]], 3],
            ],
            'alarm_report': [
                [[[], 1, 2], [[], -1]],
                [[[7, 6], 7, 7], None],
                [[[3, 8], 8, 1], None],
                [[[-5, -2, -3, -4, -1], -4, -2], [[0, 1, 1, 0, 1], 1]],
                [[[3, 5, 6, 5, 3], 2, 7], [[0, 0, 0, 0, 0], -1]],
            ],
        },
    },
    'dispatch': {
        'title': 'Dispatch jobs by priority within a capacity limit',
        'parts': [
            _part('priority_order', 'summary',
                  'priority_order(priorities): given a list of integer priorities, '
                  'return a list of original zero-based job indices ordered by highest '
                  'priority first. Keep original order for ties. '
                  'Example: priority_order([2,4,4]) -> [1,2,0].'),
            _part('fit_costs', 'bounds',
                  'fit_costs(costs, capacity): costs is a list of positive integers and '
                  'capacity is a nonnegative integer. Scan once in input order. Accept '
                  'a job and deduct its cost if it fits remaining capacity, else skip it '
                  'and continue. Return accepted zero-based indices as a list. '
                  'Example: fit_costs([3,5,2], 5) -> [0,2].'),
            _part('dispatch_jobs', 'sequence',
                  'dispatch_jobs(priorities, costs, capacity): same inputs as the helpers, '
                  'with equal-length lists in original job order. Use priority_order '
                  'then fit_costs on the reordered costs. Return accepted ORIGINAL '
                  'zero-based indices in execution order as a list. '
                  'Example: dispatch_jobs([1,3,2], [1,3,4], 4) -> [1,0].',
                  'priority_order', 'fit_costs'),
        ],
        'checks': {
            'priority_order': [
                [[[]], []],
                [[[0, 0, 0]], [0, 1, 2]],
                [[[-7, -2, -4]], [1, 2, 0]],
                [[[7, 1, 7, 4, 1]], [0, 2, 3, 1, 4]],
                [[[0, -2, 4, 9]], [3, 2, 0, 1]],
            ],
            'fit_costs': [
                [[[], 10], []],
                [[[1, 2], 0], []],
                [[[5, 4, 2], 4], [1]],
                [[[2, 4, 3, 5, 1], 6], [0, 1]],
                [[[6, 8, 1, 2, 1], 9], [0, 2, 3]],
            ],
            'dispatch_jobs': [
                [[[], [], 2], []],
                [[[1, 5], [1, 1], 0], []],
                [[[3, 7, 3, 8], [2, 3, 2, 1], 6], [3, 1, 0]],
                [[[-4, -2, -3], [2, 9, 1], 3], [2, 0]],
                [[[2, 9, 4, 1], [1, 4, 3, 1], 6], [1, 0, 3]],
            ],
        },
    },
}


REFERENCE = {
    'ring': {
        'ring_counts': '''def ring_counts(written, read, size):
    unread = written - read
    kept = min(unread, size)
    return [kept, unread - kept]
''',
        'ring_slots': '''def ring_slots(start, count, size):
    return [frame % size for frame in range(start, start + count)]
''',
        'ring_report': '''def ring_report(written, read, size):
    kept, lost = ring_counts(written, read, size)
    return [ring_slots(read + lost, kept, size), lost]
''',
    },
    'alarm': {
        'alarm_trace': '''def alarm_trace(samples, low, high):
    states = []
    active = 0
    for value in samples:
        if value >= high:
            active = 1
        elif value <= low:
            active = 0
        states.append(active)
    return states
''',
        'first_trip': '''def first_trip(states):
    return states.index(1) if 1 in states else -1
''',
        'alarm_report': '''def alarm_report(samples, low, high):
    if low >= high:
        return None
    states = alarm_trace(samples, low, high)
    return [states, first_trip(states)]
''',
    },
    'dispatch': {
        'priority_order': '''def priority_order(priorities):
    ranked = sorted([[-p, i] for i, p in enumerate(priorities)])
    return [pair[1] for pair in ranked]
''',
        'fit_costs': '''def fit_costs(costs, capacity):
    accepted = []
    for i, cost in enumerate(costs):
        if cost <= capacity:
            accepted.append(i)
            capacity -= cost
    return accepted
''',
        'dispatch_jobs': '''def dispatch_jobs(priorities, costs, capacity):
    order = priority_order(priorities)
    positions = fit_costs([costs[i] for i in order], capacity)
    return [order[i] for i in positions]
''',
    },
}
