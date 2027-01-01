"""Supplementary per-block checks, separate from the historical 15-point score."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
if __name__ == '__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit('Use check() in the parent')
    sys.path.insert(0, str(HERE.parents[1]))
from aura import cases56, evaluation57, handoff56

NAMES = ('peak_pos', 'chunks', 'block_peaks')
REASONS = {55: 'SPLIT_COUNT', 56: 'PEAK_COVERAGE', 57: 'PEAK_NOT_USED',
           58: 'WRONG_RESULT', 59: 'INPUT_CHANGED', 60: 'WRONG_SPLIT_ARGUMENTS'}


def _witness(code, functions, names, checks):
    """Executed only after the standard isolated parser and signature checks."""
    same = evaluation57.components._equal
    for (values, width), wanted in checks['block_peaks']:
        groups = [values[i:i+width] for i in range(0, len(values), width)]
        # Substitute a different valid local position for one helper at a time.
        for change in [None] + [i for i, group in enumerate(groups) if len(group) > 1]:
            ns = {'__builtins__': functions}
            exec(code, ns)
            split, peak = ns['chunks'], ns['peak_pos']
            calls, peaks = [], []
            required = wanted[:]

            def chunks(xs, w):
                calls.append((xs[:], w))
                return split(xs, w)

            def peak_pos(group):
                idx = len(peaks)
                peaks.append(group[:])
                found = peak(group)
                if change == idx:
                    return (found + 1) % len(group)
                return found

            ns.update(chunks=chunks, peak_pos=peak_pos)
            if change is not None:
                i = change
                required[i] = i * width + (wanted[i] - i * width + 1) % len(groups[i])
            data = values[:]
            try:
                result = ns['block_peaks'](data, width)
            except Exception:
                return 58
            if not same(data, values):
                return 59
            if len(calls) != 1:
                return 55
            if not same(calls[0][0], values) or not same(calls[0][1], width):
                return 60
            if not same(peaks, groups):
                return 56
            if not same(result, required):
                return 58 if change is None else 57
    return 41


def check(drafts):
    case = cases56.CASES['blocks']
    if set(drafts) != set(NAMES) or any(type(s) is not str for s in drafts.values()):
        return dict(status='FAIL', reason='WRONG_MODULES')
    checks = {n: case['public_checks'][n] + case['checks'][n] for n in NAMES}
    payload = json.dumps([[(n, drafts[n]) for n in NAMES], checks]).encode()
    try:
        with tempfile.TemporaryDirectory() as folder:
            code = subprocess.run([sys.executable, '-IBS', str(HERE)], input=payload,
                                  env={}, cwd=folder, timeout=5, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.TimeoutExpired):
        return dict(status='ERROR', reason='VERIFIER_UNAVAILABLE')
    if code == 41:
        return dict(status='PASS', reason='PER_BLOCK_DEPENDENCIES')
    if code in REASONS or code in (42, 46, 50, 52):
        return dict(status='FAIL', reason=REASONS.get(code, 'INVALID_PROGRAM'))
    return dict(status='ERROR', reason='VERIFIER_FAILURE')


if __name__ == '__main__':
    # A private child adapts the existing restricted runner. No global changes
    # are made in the scheduler, scorer, or historical evaluation process.
    base = evaluation57.components.base
    base._allowed = evaluation57._with_local_aliases
    base._METHODS = [*base._METHODS, *evaluation57._ADDED_METHODS]
    handoff56._dependency_test = _witness
    os._exit(handoff56._child())
