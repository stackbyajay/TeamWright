"""Independent offline measurements for the integer PCM gain ramp.

Only run previously inspected callables in a bounded process. This module does
not load proposed code, start a provider or provide process isolation.
"""
from fractions import Fraction
from itertools import product


def oracle(start, targets, num, den):
    """Difference the whole-step entitlement since the last arrival at a target."""
    rate = Fraction(num, den)
    elapsed = spent = 0
    current = start
    result = []
    for destination in targets:
        delta = destination - current
        elapsed += 1
        entitlement = int(elapsed * rate)
        available = entitlement - spent
        if abs(delta) <= available:
            current = destination
            elapsed = spent = 0
        else:
            current += available if delta > 0 else -available
            spent = entitlement
        result.append(current)
    return result


def _vectors():
    """Exhaustive small domain, followed by sixteen distinct boundary cases."""
    levels = range(-2, 3)
    for size in range(5):
        for start, *targets in product(levels, repeat=size + 1):
            seq = tuple(targets)
            for p, q in product(range(1, 5), repeat=2):
                yield start, seq, p, q

    big = 2**65
    for sign in (1, -1):
        for start, targets, num, den in (
            (0, (1, 1, 5, 5), 2, 3),
            (5, (8, 1, 9, -1, 4, 6, 11), 7, 5),
            (1, (7, 1, 4, -1, 1, 1, 0), 1, 5),
            (0, (9,) * 90 + (3,) * 90, 7, 64),
            (0, (5, -5) * 1024, 1001, 1000),
            (big, (big + 1, big - 3, big - 3, 0), big + 1, big),
            (0, (1, -big, big, 0), big + 1, 3),
            (0, (1, 1, big, -big), big - 1, big),
        ):
            yield sign * start, tuple(sign * x for x in targets), num, den


def _plain_ints(values):
    return type(values) is list and all(type(v) is int for v in values)


def _run(fn, start, seq, num, den, expected, previous):
    inputs = list(seq)
    try:
        answer = fn(start, inputs, num, den)
    except Exception:
        answer = None
        issue = 'exceptions'
    else:
        if not _plain_ints(answer):
            issue = 'wrong_types'
        elif answer is inputs or answer is previous:
            issue = 'aliased_list'
        elif answer != expected:
            issue = 'wrong_values'
        else:
            issue = None
    # A changed input is a failure even if the returned values were correct.
    changed = not _plain_ints(inputs) or tuple(inputs) != seq
    return issue, changed, answer


def compare(candidate, starter):
    """Evaluate the original and candidate on independent copies of each input.

    Counts of exceptions, type failures and mutations are diagnostic. A single
    input with several issues still contributes only one failure to the total.
    """
    if not callable(starter) or not callable(candidate):
        raise ValueError('two inspected callables required')
    tests = original_passes = candidate_passes = fixed = regressions = 0
    events = dict(exceptions=0, wrong_types=0, mutations=0)
    examples = []
    observed = set()
    last_original = last_candidate = None
    for start, seq, num, den in _vectors():
        tests += 1
        expected = oracle(start, seq, num, den)
        before, mutated, last_original = _run(starter, start, seq, num, den, expected, last_original)
        original_ok = before is None and not mutated
        issue, changed, last_candidate = _run(candidate, start, seq, num, den, expected, last_candidate)
        candidate_ok = issue is None and not changed
        original_passes += original_ok
        candidate_passes += candidate_ok
        fixed += not original_ok and candidate_ok
        regressions += original_ok and not candidate_ok
        if issue in events:
            events[issue] += 1
        events['mutations'] += changed
        if candidate_ok:
            continue
        category = 'regression' if original_ok else 'remaining'
        reason = issue or 'mutations'
        if (category, reason) not in observed and len(examples) < 4:
            observed.add((category, reason))
            example = dict(outcome=category, reason=reason, start=start, num=num, den=den,
                           ticks=len(seq), targets_prefix=list(seq[:8]), expected_prefix=expected[:8])
            if type(last_candidate) is list:
                example['returned_prefix'] = [
                    x if type(x) is int and x.bit_length() <= 128 else None
                    for x in last_candidate[:8]]
            examples.append(example)
    if not tests or tests == original_passes:
        raise ValueError('no reproducible failure in the starter')
    return dict(tests=tests, original_passes=original_passes, original_failures=tests-original_passes,
                candidate_passes=candidate_passes, candidate_failures=tests-candidate_passes,
                fixed=fixed, remaining=tests-original_passes-fixed, regressions=regressions,
                status='PASS' if tests == candidate_passes else 'FAIL', examples=examples, **events)
