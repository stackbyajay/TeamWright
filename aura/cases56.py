"""Six short Python assignments for the 0.5.6 local comparison.

Only the title and public contracts, including their examples, belong in prompts.
The five private rows per function are literal, independent of reference execution.
"""


def _part(name, skill, spec, *needs):
    return dict(name=name, skill=skill, spec=spec, needs=list(needs))


CASES = {
    'mix': {
        'level': 'simple',
        'title': 'Mix two audio signals with saturation',
        'parts': [
            _part('clip', 'bounds',
                  'clip(x, limit): clamp integer x to [-limit, limit] inclusive. '
                  'limit is a nonnegative integer. Example: clip(-8, 5) -> -5.'),
            _part('pair_sums', 'sequence',
                  'pair_sums(a, b): return a list of elementwise sums of two equal-length '
                  'integer lists. Example: pair_sums([3,1], [2,-1]) -> [5,0].'),
            _part('mix_audio', 'summary',
                  'mix_audio(a, b, limit): call pair_sums then call clip on each sum with limit. '
                  'Return the list in sample order. Do not redefine either helper. '
                  'Example: mix_audio([5,1], [2,-3], 4) -> [4,-2].',
                  'clip', 'pair_sums'),
        ],
        'public_checks': {
            'clip': [[[-8, 5], -5]],
            'pair_sums': [[[[3, 1], [2, -1]], [5, 0]]],
            'mix_audio': [[[[5, 1], [2, -3], 4], [4, -2]]],
        },
        'checks': {
            'clip': [
                [[12, 5], 5],
                [[-6, 3], -3],
                [[-3, 3], -3],
                [[2, 7], 2],
                [[-11, 0], 0],
            ],
            'pair_sums': [
                [[[], []], []],
                [[[-3], [2]], [-1]],
                [[[1, 2, 3], [0, -2, -7]], [1, 0, -4]],
                [[[0, 0], [3, -4]], [3, -4]],
                [[[-8, 9, -8, 9], [-9, 8, 9, -8]], [-17, 17, 1, 1]],
            ],
            'mix_audio': [
                [[[], [], 7], []],
                [[[5, -6], [-2, 1], 0], [0, 0]],
                [[[-9, 3, 1], [8, 2, -8], 4], [-1, 4, -4]],
                [[[5, 9, -3, 0], [-9, -7, -1, 4], 4], [-4, 2, -4, 4]],
                [[[-20], [30], 8], [8]],
            ],
        },
    },
    'stock': {
        'level': 'simple',
        'title': 'Plan a shelf refill',
        'parts': [
            _part('remaining', 'sequence',
                  'remaining(stock, sold): subtract sold from stock per item, flooring at zero. '
                  'Both are equal-length nonnegative integer lists. Return a list. '
                  'Example: remaining([5,2], [1,3]) -> [4,0].'),
            _part('refill', 'summary',
                  'refill(counts, target): return total units to add to bring each count '
                  'below target up to target. counts is a list of nonnegative integers and target is a nonnegative integer. '
                  'Example: refill([1,5], 3) -> 2.'),
            _part('restock', 'bounds',
                  'restock(stock, sold, target): call remaining then refill. Return '
                  '[indices below target in ascending zero-based order, total units to add]. '
                  'Do not redefine either helper. '
                  'Example: restock([6,2], [2,1], 3) -> [[1],2].',
                  'remaining', 'refill'),
        ],
        'public_checks': {
            'remaining': [[[[5, 2], [1, 3]], [4, 0]]],
            'refill': [[[[1, 5], 3], 2]],
            'restock': [[[[6, 2], [2, 1], 3], [[1], 2]]],
        },
        'checks': {
            'remaining': [
                [[[], []], []],
                [[[3, 0], [3, 0]], [0, 0]],
                [[[1, 5, 3], [4, 2, 0]], [0, 3, 3]],
                [[[0], [8]], [0]],
                [[[6, 9], [5, 2]], [1, 7]],
            ],
            'refill': [
                [[[], 7], 0],
                [[[3, 4], 3], 0],
                [[[0, 7, 0], 4], 8],
                [[[0, 1], 0], 0],
                [[[2, 9, 1, 4], 5], 8],
            ],
            'restock': [
                [[[], [], 2], [[], 0]],
                [[[0, 2], [1, 0], 0], [[], 0]],
                [[[2, 6, 5, 1], [5, 3, 1, 0], 3], [[0, 3], 5]],
                [[[5, 5, 5], [0, 1, 2], 5], [[1, 2], 3]],
                [[[0, 7, 3], [0, 7, 5], 4], [[0, 1, 2], 12]],
            ],
        },
    },
    'blocks': {
        'level': 'medium',
        'title': 'Locate peaks in consecutive sample blocks',
        'parts': [
            _part('peak_pos', 'summary',
                  'peak_pos(block): return the first zero-based index of the largest '
                  'absolute value in a nonempty integer list. Example: peak_pos([1,-3]) -> 1.'),
            _part('chunks', 'bounds',
                  'chunks(samples, width): split an integer list into consecutive nonempty '
                  'lists of width items, keeping a short tail. width is a positive integer. '
                  'Example: chunks([2,0,4], 2) -> [[2,0],[4]].'),
            _part('block_peaks', 'sequence',
                  'block_peaks(samples, width): call chunks then peak_pos per chunk. Return a list '
                  'of peak indices in the ORIGINAL samples, one per chunk in order. '
                  'Do not redefine either helper. '
                  'Example: block_peaks([0,3,4,-1], 2) -> [1,2].',
                  'peak_pos', 'chunks'),
        ],
        'public_checks': {
            'peak_pos': [[[[1, -3]], 1]],
            'chunks': [[[[2, 0, 4], 2], [[2, 0], [4]]]],
            'block_peaks': [[[[0, 3, 4, -1], 2], [1, 2]]],
        },
        'checks': {
            'peak_pos': [
                [[[0]], 0],
                [[[-4, 4, 1]], 0],
                [[[0, -3, 3, -1]], 1],
                [[[1, 0, -7]], 2],
                [[[-1, 3, 3, 0]], 1],
            ],
            'chunks': [
                [[[], 3], []],
                [[[-4, 3], 5], [[-4, 3]]],
                [[[5, 2, 0], 1], [[5], [2], [0]]],
                [[[4, 5, 6, 7], 2], [[4, 5], [6, 7]]],
                [[[1, 2, 3, 4, 5], 3], [[1, 2, 3], [4, 5]]],
            ],
            'block_peaks': [
                [[[], 4], []],
                [[[0, -5, 1], 5], [1]],
                [[[-2, 2, 0, -4, 8], 2], [0, 3, 4]],
                [[[0, -6, 6, 1, 1, -5, -4, 4], 3], [1, 5, 6]],
                [[[3, 3, -2], 1], [0, 1, 2]],
            ],
        },
    },
    'labels': {
        'level': 'medium',
        'title': 'Report frequent event IDs in encounter order',
        'parts': [
            _part('qualify', 'bounds',
                  'qualify(ids, key, minimum): count integer key in integer list ids. Return '
                  'that count if at least minimum, else zero. minimum is a positive integer. '
                  'Example: qualify([4,7,4], 4, 2) -> 2.'),
            _part('first_ids', 'sequence',
                  'first_ids(ids): return each distinct integer from list ids once, in order '
                  'of first appearance. Example: first_ids([3,1,3]) -> [3,1].'),
            _part('frequent', 'summary',
                  'frequent(ids, minimum): call first_ids then qualify on the ORIGINAL list. '
                  'Return [ID, count] pairs as a list in first appearance order, excluding '
                  'zero counts. Do not redefine either helper. '
                  'Example: frequent([2,2,5], 2) -> [[2,2]].',
                  'qualify', 'first_ids'),
        ],
        'public_checks': {
            'qualify': [[[[4, 7, 4], 4, 2], 2]],
            'first_ids': [[[[3, 1, 3]], [3, 1]]],
            'frequent': [[[[2, 2, 5], 2], [[2, 2]]]],
        },
        'checks': {
            'qualify': [
                [[[], 3, 1], 0],
                [[[0, -1], 3, 2], 0],
                [[[2, 2, 1], 2, 3], 0],
                [[[-3, 2, -3, -3], -3, 2], 3],
                [[[5, 0, 0, 5], 0, 2], 2],
            ],
            'first_ids': [
                [[[]], []],
                [[[7, 7, 7]], [7]],
                [[[0, -1, 0, 5, -1]], [0, -1, 5]],
                [[[9, 2, -3]], [9, 2, -3]],
                [[[4, 2, 2, 0, 4, 1, 0]], [4, 2, 0, 1]],
            ],
            'frequent': [
                [[[], 1], []],
                [[[1, 3, 1], 3], []],
                [[[7, 1, 1, 7, 1, 4], 2], [[7, 2], [1, 3]]],
                [[[5, 0, -1, -1, 0, -1], 2], [[0, 2], [-1, 3]]],
                [[[2, -3, 2, 0], 1], [[2, 2], [-3, 1], [0, 1]]],
            ],
        },
    },
    'outages': {
        'level': 'complex',
        'title': 'Calculate uptime in reporting windows',
        'parts': [
            _part('coalesce', 'sequence',
                  'coalesce(spans): spans is a list of integer pairs [a,b] meaning a <= t < b, '
                  'a < b, sorted by start. Merge touching or overlapping spans. Return sorted '
                  'pairs as lists. Example: coalesce([[1,3],[2,4]]) -> [[1,4]].'),
            _part('covered', 'summary',
                  'covered(spans, lo, hi): return total length of disjoint spans inside '
                  '[lo,hi), clipping to that window. Integer lo <= hi. '
                  'Example: covered([[2,6]], 1, 4) -> 2.'),
            _part('uptime', 'bounds',
                  'uptime(spans, windows): spans are outages as for coalesce. Call coalesce '
                  'then covered to return a list of outage-free lengths for [lo,hi] windows '
                  'in input order, each excluding hi. Do not redefine either helper. '
                  'Example: uptime([[2,3]], [[1,4]]) -> [2].',
                  'coalesce', 'covered'),
        ],
        'public_checks': {
            'coalesce': [[[[[1, 3], [2, 4]]], [[1, 4]]]],
            'covered': [[[[[2, 6]], 1, 4], 2]],
            'uptime': [[[[[2, 3]], [[1, 4]]], [2]]],
        },
        'checks': {
            'coalesce': [
                [[[]], []],
                [[[[1, 2], [2, 3], [3, 4]]], [[1, 4]]],
                [[[[-4, 5], [-3, 2], [4, 7]]], [[-4, 7]]],
                [[[[0, 1], [2, 3], [5, 9]]], [[0, 1], [2, 3], [5, 9]]],
                [[[[1, 3], [1, 7], [1, 7], [8, 10], [9, 11]]], [[1, 7], [8, 11]]],
            ],
            'covered': [
                [[[], -3, 8], 0],
                [[[[0, 9]], 3, 3], 0],
                [[[[-2, 1], [3, 5]], 1, 3], 0],
                [[[[-6, -1], [0, 3], [7, 10]], -3, 9], 7],
                [[[[-5, 8]], -1, 4], 5],
            ],
            'uptime': [
                [[[], [[1, 6], [-1, 1]]], [5, 2]],
                [[[[0, 7]], []], []],
                [[[[1, 5], [3, 7], [9, 12]], [[6, 11], [0, 8], [1, 7]]], [2, 2, 0]],
                [[[[-4, 0], [-2, -1], [0, 3]], [[-6, 6], [0, 0], [-3, 1]]], [5, 0, 0]],
                [[[[1, 4], [1, 8], [10, 11]], [[8, 10], [0, 12], [11, 14]]], [2, 4, 3]],
            ],
        },
    },
    'bursts': {
        'level': 'complex',
        'title': 'Find the busiest burst of events',
        'parts': [
            _part('top_index', 'summary',
                  'top_index(totals): return the first zero-based index of the maximum '
                  'in a nonempty integer list. Example: top_index([1,3,2]) -> 1.'),
            _part('burst_ranges', 'bounds',
                  'burst_ranges(times, gap): times is a nondecreasing integer list. Split '
                  'where consecutive times differ by MORE than nonnegative integer gap. '
                  'Return zero-based index pairs [start,end] as lists in order, end EXCLUSIVE. '
                  'Example: burst_ranges([1,2,7], 2) -> [[0,2],[2,3]].'),
            _part('busiest', 'sequence',
                  'busiest(times, weights, gap): weights is an equal-length integer list. '
                  'Call burst_ranges then top_index on burst weight sums. Return [start,end,sum] '
                  'for the first maximum, or [] if empty. Do not redefine either helper. '
                  'Example: busiest([1,4], [3,5], 1) -> [1,2,5].',
                  'top_index', 'burst_ranges'),
        ],
        'public_checks': {
            'top_index': [[[[1, 3, 2]], 1]],
            'burst_ranges': [[[[1, 2, 7], 2], [[0, 2], [2, 3]]]],
            'busiest': [[[[1, 4], [3, 5], 1], [1, 2, 5]]],
        },
        'checks': {
            'top_index': [
                [[[-5]], 0],
                [[[3, 3, 1]], 0],
                [[[-5, -3, -3]], 1],
                [[[0, 0, 0]], 0],
                [[[1, 7, 0, 8]], 3],
            ],
            'burst_ranges': [
                [[[], 0], []],
                [[[7], 1], [[0, 1]]],
                [[[0, 1, 2, 3], 1], [[0, 4]]],
                [[[-1, -1, 1, 1, 2], 0], [[0, 2], [2, 4], [4, 5]]],
                [[[0, 3, 5, 8, 11, 12], 2], [[0, 1], [1, 3], [3, 4], [4, 6]]],
            ],
            'busiest': [
                [[[], [], 1], []],
                [[[2, 2, 4, 4, 7], [2, 3, 1, 4, 5], 0], [0, 2, 5]],
                [[[-3, -2, 1, 4, 5], [-3, -3, -2, -2, -3], 1], [2, 3, -2]],
                [[[0, 2, 4, 6], [2, -3, 8, 1], 2], [0, 4, 8]],
                [[[0, 2, 6, 8, 10], [9, -4, 2, 2, 3], 2], [2, 5, 7]],
            ],
        },
    },
}


REFERENCE = {
    'mix': {
        'clip': '''def clip(x, limit):
    return min(limit, max(-limit, x))
''',
        'pair_sums': '''def pair_sums(a, b):
    return [x + y for x, y in zip(a, b)]
''',
        'mix_audio': '''def mix_audio(a, b, limit):
    return [clip(x, limit) for x in pair_sums(a, b)]
''',
    },
    'stock': {
        'remaining': '''def remaining(stock, sold):
    return [max(0, x - y) for x, y in zip(stock, sold)]
''',
        'refill': '''def refill(counts, target):
    return sum(max(0, target - n) for n in counts)
''',
        'restock': '''def restock(stock, sold, target):
    counts = remaining(stock, sold)
    indices = [i for i, n in enumerate(counts) if n < target]
    return [indices, refill(counts, target)]
''',
    },
    'blocks': {
        'peak_pos': '''def peak_pos(block):
    magnitudes = [abs(x) for x in block]
    return magnitudes.index(max(magnitudes))
''',
        'chunks': '''def chunks(samples, width):
    return [samples[i:i + width] for i in range(0, len(samples), width)]
''',
        'block_peaks': '''def block_peaks(samples, width):
    return [i * width + peak_pos(b) for i, b in enumerate(chunks(samples, width))]
''',
    },
    'labels': {
        'qualify': '''def qualify(ids, key, minimum):
    count = ids.count(key)
    return count if count >= minimum else 0
''',
        'first_ids': '''def first_ids(ids):
    seen = []
    for key in ids:
        if key not in seen:
            seen.append(key)
    return seen
''',
        'frequent': '''def frequent(ids, minimum):
    pairs = []
    for key in first_ids(ids):
        count = qualify(ids, key, minimum)
        if count:
            pairs.append([key, count])
    return pairs
''',
    },
    'outages': {
        'coalesce': '''def coalesce(spans):
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    return merged
''',
        'covered': '''def covered(spans, lo, hi):
    return sum(max(0, min(b, hi) - max(a, lo)) for a, b in spans)
''',
        'uptime': '''def uptime(spans, windows):
    merged = coalesce(spans)
    return [hi - lo - covered(merged, lo, hi) for lo, hi in windows]
''',
    },
    'bursts': {
        'top_index': '''def top_index(totals):
    return totals.index(max(totals))
''',
        'burst_ranges': '''def burst_ranges(times, gap):
    groups = []
    start = 0
    for i in range(1, len(times)):
        if times[i] - times[i - 1] > gap:
            groups.append([start, i])
            start = i
    if times:
        groups.append([start, len(times)])
    return groups
''',
        'busiest': '''def busiest(times, weights, gap):
    groups = burst_ranges(times, gap)
    if not groups:
        return []
    totals = [sum(weights[a:b]) for a, b in groups]
    best = top_index(totals)
    return groups[best] + [totals[best]]
''',
    },
}
