"""Post-study regression cases. These are known examples, never new trial work."""
from copy import deepcopy

from .cases56 import CASES


def windows():
    case = deepcopy(CASES['outages'])
    case['boundary_checks'] = {'covered': [
        [[[[0, 1]], 3, 4], 0],
        [[[[-7, -2]], 0, 5], 0],
        [[[[0, 2], [5, 8]], 4, 7], 2],
        [[[[0, 1], [3, 5], [7, 8]], 2, 6], 2],
        [[[[1, 2], [6, 9]], 4, 4], 0],
    ]}
    return case
