"""Independent positive control. Include boundary sentinels as virtual readings."""
def gaps(samples, start, stop):
    if not isinstance(samples, list) or type(start) is not int or type(stop) is not int:
        raise ValueError
    if start < 0 or start > stop or any(type(x) is not int for x in samples):
        raise ValueError
    from itertools import pairwise
    seq = [start-1, *samples, stop]
    if any(x >= y for x,y in pairwise(seq)):
        raise ValueError
    return [(x+1, y) for x,y in pairwise(seq) if x+1 < y]
