"""Additional isolated checks for the clipping consumer and both dependencies."""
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
from aura import evaluation57, handoff56

NAMES = ('periods', 'first_clip', 'clip_positions')
PROBES = (
    ([], 3, 4),
    ([0], 8, 1),
    ([-3, 3, 2, -4, 0], 1, 3),
    ([1, -2, 0, 0, 1, -1, 0], 3, 3),
    ([-2, -5, 7, -1, 2, 0, 0, 5], 3, 5),
    ([5, -9, -1, -7, 8, 0], 2, 5),
    ([7, -3, 13, 0, 2, -8, 0, 3, 12], 4, 8),
    ([32767, -32768, 0, 1, -2, 2147483648], 2, 32768),
    # Check the sixth period and later periods independently, including
    # a hit at a nonzero offset, a clean period and a short final period.
    ([0, 1, 0, -1, 2, -2, 3, 0, 2, 1, 0, -7, 0, 0, 8], 2, 7),
    ([0, 1, -3, 7, 6, -5, 2, 8, 1, 0, 0, 1, -6], 1, 5),
    ([1, -8, 2, 0, 4, 0, -3, 7, 0] * 3 + [0, 8], 3, 7),
    # Exercise long sequences with clean, first-hit and late-hit periods.
    # Intervene on each helper result, including the final partial block.
    ([0, -8, 2, 0, 0, 0, 9, 0, -8] * 11 + [0, 8], 3, 8),
    ([0, 5, 0, -5, 4, 0, 0, -4] * 5 + [-5], 1, 5),
)
REASONS = {
    55: 'PERIOD_COUNT', 56: 'PERIOD_ARGUMENTS', 57: 'PERIOD_OUTPUT',
    58: 'CLIP_COVERAGE', 59: 'CLIP_OUTPUT', 60: 'WRONG_RESULT',
    61: 'PERIOD_NOT_USED', 62: 'CLIP_NOT_USED', 63: 'INPUT_MUTATION',
    64: 'RUNTIME_EXCEPTION',
}


def _first(block, limit):
    return next((i for i, x in enumerate(block) if abs(x) >= limit), -1)


def _probe(code, functions, values, size, threshold, intervention, index, alternate_local):
    """Called only inside the restricted child with a fresh namespace per probe."""
    same = evaluation57.components._equal
    ns = {'__builtins__': functions.copy()}
    exec(code, ns)
    split, find = ns['periods'], ns['first_clip']
    groups = [values[i:i+size] for i in range(0, len(values), size)]
    supplied = [g[:] for g in groups]
    if intervention == 'period':
        # Preserve the number of frames while changing one period's clip status.
        original = groups[index]
        alternate = [0] * len(original)
        if _first(original, threshold) < 0:
            alternate[-1] = -threshold
        supplied[index] = alternate
    required = []
    for i, group in enumerate(supplied):
        local = _first(group, threshold)
        if intervention == 'clip' and index == i:
            local = alternate_local
        required.append(-1 if local < 0 else i * size + local)
    calls, issues = [], []

    def periods(samples, width):
        if calls:
            issues.append(55)
        calls.append('periods')
        if not same(samples, values) or not same(width, size):
            issues.append(56)
        result = split(samples, width)
        if not same(samples, values):
            issues.append(63)
        if not same(result, groups):
            issues.append(57)
        if intervention == 'period':
            result[index] = supplied[index][:]
        return result

    def first_clip(block, limit):
        i = len(calls) - 1
        if not (0 <= i < len(supplied) and calls[0] == 'periods'
                and same(block, supplied[i]) and same(limit, threshold)):
            issues.append(61 if intervention == 'period' else 58)
        calls.append('first_clip')
        saved = block[:]
        result = find(block, limit)
        if not same(block, saved):
            issues.append(63)
        if not same(result, _first(saved, limit)):
            issues.append(59)
        if intervention == 'clip' and index == i:
            return alternate_local
        return result

    ns.update(periods=periods, first_clip=first_clip)
    data = values[:]
    result = ns['clip_positions'](data, size, threshold)
    if issues:
        return issues[0]
    if not same(data, values):
        return 63
    if calls.count('periods') != 1:
        return 55
    if calls != ['periods'] + ['first_clip'] * len(groups):
        return 58
    if not same(result, required):
        return {'period': 61, 'clip': 62, 'normal': 60}[intervention]
    return 41


def _witness(code, functions, names, checks):
    try:
        for values, size, threshold in PROBES:
            interventions = [('normal', None, None)]
            for i, start in enumerate(range(0, len(values), size)):
                block = values[start:start+size]
                interventions.append(('period', i, None))
                # Change presence and position separately. Using a returned
                # sign but recomputing the actual offset must not count.
                actual = _first(block, threshold)
                interventions.extend(('clip', i, pos) for pos in range(-1, len(block))
                                     if pos != actual)
            for mode, index, alternate in interventions:
                status = _probe(code, functions, values, size, threshold, mode, index, alternate)
                if status != 41:
                    return status
        return 41
    except (MemoryError, RecursionError):
        raise
    except Exception:
        return 64


def check(drafts):
    """Return a supplementary gate. The ordinary private grade remains mandatory."""
    if (type(drafts) is not dict or set(drafts) != set(NAMES)
            or any(type(source) is not str for source in drafts.values())):
        return dict(status='FAIL', reason='WRONG_MODULES')
    # The common parser uses the first argument list to validate each arity.
    signatures = {'periods': [[[[], 1], []]], 'first_clip': [[[[], 1], -1]],
                  'clip_positions': [[[[], 1, 1], []]]}
    payload = json.dumps([[(n, drafts[n]) for n in NAMES], signatures]).encode()
    try:
        with tempfile.TemporaryDirectory() as folder:
            code = subprocess.run([sys.executable, '-IBS', str(HERE)], input=payload,
                                  env={}, cwd=folder, timeout=5, stdout=subprocess.DEVNULL,
                                  stderr=subprocess.DEVNULL).returncode
    except (OSError, subprocess.TimeoutExpired):
        return dict(status='ERROR', reason='VERIFIER_UNAVAILABLE')
    if code == 41:
        return dict(status='PASS', reason='PER_PERIOD_DEPENDENCIES')
    if code in REASONS or code in (42, 46, 48, 50, 52):
        return dict(status='FAIL', reason=REASONS.get(code, 'INVALID_PROGRAM'))
    return dict(status='ERROR', reason='VERIFIER_FAILURE')


if __name__ == '__main__':
    # Only the isolated, one-use process installs this probe. The existing
    # child enforces resource limits and seccomp before parsing worker text.
    base = evaluation57.components.base
    base._allowed = evaluation57._with_local_aliases
    base._METHODS = [*base._METHODS, *evaluation57._ADDED_METHODS]
    handoff56._dependency_test = _witness
    os._exit(handoff56._child())
