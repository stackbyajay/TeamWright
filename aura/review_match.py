"""Offline scoring for paired self-review and independent review of one draft."""
from hashlib import sha256
import re

from .engineering import require

_ID = {'case', 'brief_sha256', 'tests_sha256'}
_STAGES = ('first', 'solo', 'team')
_ATTEMPT = {'worker', 'source', 'elapsed_ms', 'passed', 'failed', 'parent'}


def _fields(record, keys):
    require(type(record) is dict and all(type(k) is str for k in record)
            and record.keys() == keys, f'expected exactly {sorted(keys)}')


def _label(value):
    return type(value) is str and value and value.strip() == value and value.isprintable()


def _methods(names):
    require(type(names) is list and all(_label(n) for n in names), 'invalid method list')
    result = set(names)
    require(len(names) == len(result), 'duplicate method')
    return result


def _score(attempt, methods, first, max_bytes, max_ms):
    _fields(attempt, _ATTEMPT)
    parent = attempt['parent']
    if first is None:
        require(parent is None, 'first attempt cannot have a parent')
    else:
        require(type(parent) is str and parent == first['source_sha256'], 'wrong draft')
    require(_label(attempt['worker']), 'invalid worker')
    passed, failed = _methods(attempt['passed']), _methods(attempt['failed'])
    require(passed.isdisjoint(failed) and passed | failed == methods,
            'each registered method must have exactly one outcome')
    elapsed = attempt['elapsed_ms']
    require(type(elapsed) is int and elapsed > 0, 'invalid duration')
    require(type(attempt['source']) is str, 'invalid source')
    data = attempt['source'].encode('utf-8')
    over = len(data) > max_bytes or elapsed > max_ms
    eligible = not over and (first is None or not first['over_cap'])
    solved = int(eligible and not failed and bool(attempt['source'].strip()))
    result = dict(worker=attempt['worker'], parent=parent, source_sha256=sha256(data).hexdigest(),
                  passed=attempt['passed'].copy(), failed=attempt['failed'].copy(),
                  solved=solved, over_cap=int(over), stage_bytes=len(data), stage_ms=elapsed,
                  bytes=len(data), elapsed_ms=elapsed)
    if first is not None:
        result['bytes'] += first['bytes']
        result['elapsed_ms'] += first['elapsed_ms']
        result['fixes'] = int(solved > first['solved'])
        result['regressions'] = int(solved < first['solved'])
    return result


def _summary(rows):
    result = dict(cases=len(rows))
    for stage in _STAGES:
        keys = ['solved', 'bytes', 'elapsed_ms', 'over_cap']
        if stage != 'first':
            keys.extend(('fixes', 'regressions'))
        result[stage] = {k: sum(r[stage][k] for r in rows) for k in keys}
    for outcome, key in [('win', 'wins'), ('tie', 'ties'), ('loss', 'losses')]:
        result[key] = sum(r['outcome'] == outcome for r in rows)
    return result


def compare(rounds, manifest, *, max_bytes=2500, max_ms=120000):
    """Score all registered cases in order. Wins and losses are from team's perspective.

    A solve requires nonblank source and every registered test passing. Each arm
    pays for the common first attempt and its revision. Either stage exceeding
    its own cap disqualifies that arm. Over-cap counts refer to the stage alone.
    """
    require(all(type(v) is int and v > 0 for v in (max_bytes, max_ms)), 'invalid caps')
    require(type(rounds) is list and type(manifest) is list and len(rounds) == len(manifest),
            'expected one round per registered case')
    cases, groups, workers = [], {}, set()
    seen = {k: set() for k in _ID}
    for row, spec in zip(rounds, manifest):
        _fields(spec, _ID | {'cohort', 'methods'})
        _fields(row, _ID.union(_STAGES))
        cohort = spec['cohort']
        require(_label(cohort) and _label(spec['case']), 'invalid case or cohort')
        for key in _ID:
            value = spec[key]
            require(type(value) is str and type(row[key]) is str and value == row[key],
                    f'mismatched {key}')
            if key != 'case':
                require(re.fullmatch('[0-9a-f]{64}', value), f'invalid {key}')
            require(value not in seen[key], f'reused {key}')
            seen[key].add(value)
        methods = _methods(spec['methods'])
        require(methods, 'empty test suite')
        case = {k: spec[k] for k in ('case', 'cohort', 'brief_sha256', 'tests_sha256')}
        for stage in _STAGES:
            case[stage] = _score(row[stage], methods, case.get('first'), max_bytes, max_ms)
        first, solo, team = (case[s] for s in _STAGES)
        seen_outcomes = {}
        for attempt in (first, solo, team):
            key = attempt['source_sha256']
            passed = set(attempt['passed'])
            require(seen_outcomes.setdefault(key, passed) == passed,
                    'identical source has conflicting outcomes')
        author, reviewer = first['worker'].casefold(), team['worker'].casefold()
        require(author == solo['worker'].casefold() and author != reviewer, 'wrong review roles')
        require(workers.isdisjoint((author, reviewer)), 'worker reused across cases')
        workers.update((author, reviewer))
        case['outcome'] = ('loss', 'tie', 'win')[1 + team['solved'] - solo['solved']]
        cases.append(case)
        groups.setdefault(cohort, []).append(case)
    require(len(groups) >= 2, 'expected at least two cohorts')
    cohorts = {name: _summary(group) for name, group in groups.items()}
    return dict(cases=cases, cohorts=cohorts, aggregate=_summary(cases),
                team_leads_all_cohorts=all(c['wins'] > c['losses'] for c in cohorts.values()),
                max_bytes=max_bytes, max_ms=max_ms,
                caveat='Operator-reported identities, timings and outcomes. Only UTF-8 source '
                       'byte and elapsed time caps apply. No inference accounting.')


def add_cli(sub):
    from pathlib import Path
    from .dialogue import read

    cmd = sub.add_parser('review-match', help='Score paired self-review and peer review records offline')
    cmd.add_argument('manifest', type=Path, help='ordered cases and method identities registered before work')
    cmd.add_argument('rounds', type=Path, help='recorded attempts and method results')
    cmd.add_argument('--max-bytes', type=int, default=2500, help='source bytes allowed per stage')
    cmd.add_argument('--max-ms', type=int, default=120000, help='elapsed milliseconds allowed per stage')
    cmd.set_defaults(handler=lambda args: compare(read(args.rounds), read(args.manifest),
                                                  max_bytes=args.max_bytes, max_ms=args.max_ms))
