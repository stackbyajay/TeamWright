def loadcurve(jobs):
    if type(jobs) is not list:
        raise ValueError
    events = []
    for job in jobs:
        if type(job) is not tuple or len(job) != 3 or any(type(v) is not int for v in job):
            raise ValueError
        start, stop, units = job
        if start >= stop or units <= 0:
            raise ValueError
        events.extend([(start, units), (stop, -units)])

    spans = []
    previous = None
    total = 0
    for tick, delta in sorted(events):
        if tick == previous:
            total = delta
            continue
        if total > 0:
            if spans and spans[-1][1:] == (previous, total):
                spans[-1] = (spans[-1][0], tick, total)
            else:
                spans.append((previous, tick, total))
        total += delta
        previous = tick
    return spans
