"""Combine the net change at each boundary before building output spans."""
from itertools import groupby
from operator import itemgetter


def loadcurve(jobs):
    if type(jobs) is not list:
        raise ValueError
    edges = []
    for entry in jobs:
        if type(entry) is not tuple or len(entry) != 3:
            raise ValueError
        left, right, weight = entry
        if not (type(left) is type(right) is type(weight) is int):
            raise ValueError
        if not (left < right and weight > 0):
            raise ValueError
        edges.append((left, weight))
        edges.append((right, -weight))

    edges.sort(key=itemgetter(0))
    answer = []
    demand = 0
    begin = None
    for time, boundary in groupby(edges, key=itemgetter(0)):
        change = sum(amount for _, amount in boundary)
        if change == 0:
            continue
        if demand:
            answer.append((begin, time, demand))
        begin = time
        demand += change
    return answer
