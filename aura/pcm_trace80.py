"""Explain PCM16 position errors using public observations, without executing proposals.

A unique match only distinguishes the mechanisms in this module. No trace
substitutes for an independent verification or authorizes a repair.
"""
from itertools import zip_longest

from .diagnosis65 import parse
from .engineering import require


def rail_positions(samples, channels):
    """Count frames directly from the interleaved stream, independently of both helpers."""
    require(type(channels) is int and 1 <= channels <= 32, 'invalid channel count')
    require(type(samples) is list and len(samples) % channels == 0
            and len(samples) <= channels * 4096, 'expected at most one complete block')
    frames = [[] for _ in range(channels)]
    for i, value in enumerate(samples):
        require(type(value) is int and -32768 <= value <= 32767, 'invalid PCM16 value')
        if value in (-32768, 32767):
            frame, channel = divmod(i, channels)
            frames[channel].append(frame)
    return frames


def _first(actual, predicted):
    for channel, (row, other) in enumerate(zip(actual, predicted, strict=True)):
        for event, (a, p) in enumerate(zip_longest(row, other)):
            if a != p:
                return dict(channel=channel, event=event, observed=a, predicted=p)
    return None


def investigate(samples, channels, observed):
    """Compare full channel rows, including missing or surplus hits."""
    frames = rail_positions(samples, channels)
    require(type(observed) is list and len(observed) == channels and all(
        type(row) is list and len(row) <= 4096 and all(
            type(i) is int and 0 <= i < 2**63 for i in row) for row in observed),
        'invalid measured output')
    offsets = [[i * channels + ch for i in row] for ch, row in enumerate(frames)]
    predictions = {
        'frame': frames,
        'interleaved_sample': offsets,
        'byte': [[2 * i for i in row] for row in offsets],
        'skip_first': [[i for i in row if i] for row in frames],
        'skip_and_rebase': [[i - 1 for i in row if i] for row in frames],
    }
    if channels == 2:
        predictions['swap'] = frames[::-1]
    conflicts = {k: _first(observed, v) for k, v in predictions.items()}
    matches = [k for k, v in conflicts.items() if v is None]
    if 'frame' in matches:
        status = 'NO_FAILURE'
    elif not matches:
        status = 'UNKNOWN'
    else:
        status = 'UNIQUE' if len(matches) == 1 else 'AMBIGUOUS'
    return dict(status=status, matches=matches, conflicts=conflicts, frames=frames,
                mechanism=matches[0] if status == 'UNIQUE' else None)


def assess_stereo(source, samples, observed, probe):
    """Check the four public WAV hypotheses and one channel-1 prediction as data.

    A sample-rate change alone cannot alter integer positions in unchanged
    decoded samples. When no listed mechanism is distinguishable, abstain.
    """
    answer = parse(source)
    trace = investigate(samples, 2, observed)
    probe_hits = rail_positions(probe, 2)[1]
    require(len(probe_hits) == 1, 'probe must have one channel-1 event')
    claims = {'A': ['skip_first', 'skip_and_rebase'], 'B': ['swap'],
              'C': ['interleaved_sample'], 'D': ['frame']}
    choice = claims[answer['cause']]
    conflicts = trace['conflicts']
    rejected = all(conflicts[name] is not None for name in choice)
    first = conflicts['frame']
    failures = ['cause'] if rejected else []
    if first is not None:
        for key, field in [('block','channel'), ('local','observed'), ('expected','predicted')]:
            if answer[key] != first[field]:
                failures.append(key)
    if answer['probe'] != probe_hits[0]:
        failures.append('probe')
    if failures:
        status = 'REJECT'
    elif first and trace['mechanism'] in choice:
        status = 'CONSISTENT'
    else:
        status = 'INCONCLUSIVE'
    return dict(status=status, mismatches=sorted(failures), first_difference=first,
                counterexamples={k:conflicts[k] for k in choice} if rejected else {},
                trace=trace, repair_authorized=False)
