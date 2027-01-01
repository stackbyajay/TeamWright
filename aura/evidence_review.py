"""Evidence collected by trusted task adapters. No provider or write authority."""
from copy import deepcopy
from hashlib import sha256

from .engineering import digest, require


def _text(value):
    return type(value) is str and bool(value.strip())


def _input(value):
    if type(value) is list:
        return all(_input(item) for item in value)
    if type(value) is dict:
        return all(_text(k) and _input(v) for k, v in value.items())
    return type(value) in (int, bool, str)


def _output(value):
    return (type(value) is int or
            (type(value) is list and bool(value) and all(type(i) is int for i in value)))


def _run(fn, value):
    args = deepcopy(value)
    result = deepcopy(fn(args))
    require(digest(args) == digest(value), 'probe input mutated')
    require(_output(result), 'expected integer or nonempty vector of integers')
    return result


def measure(case, source, contract, probes, observe, required, rival):
    """Measure reviewed code against an independent specification and a rival.

    Adapters own source pinning and execution isolation. Only data leaves this
    function. At least one shared failure and one discriminating input must exist.
    """
    require(all(map(_text, (case, source, contract))), 'missing case, source or contract')
    require(type(probes) is dict and len(probes) >= 2 and all(map(_text, probes))
            and all(map(_input, probes.values())), 'invalid probes')
    require(len({digest(x) for x in probes.values()}) == len(probes), 'duplicate input')
    functions = (observe, required, rival)
    require(all(map(callable, functions)), 'incomplete measurement adapters')
    rows = []
    for name, value in deepcopy(probes).items():
        actual, wanted, other = [_run(f, value) for f in functions]
        require(type(actual) is type(wanted) is type(other) and
                (type(actual) is int or len(actual) == len(wanted) == len(other)),
                'incompatible measurement shapes')
        rows.append(dict(id=name, input=value, observed=actual, required=wanted, rival=other))
    # Re-run in reverse order to catch shared state and stale measurements.
    for row in reversed(rows):
        for fn, field in zip(functions, ('observed', 'required', 'rival'), strict=True):
            require(_run(fn, row['input']) == row[field], 'unstable ' + field)
    failures = [r['id'] for r in rows if r['observed'] != r['required']]
    separates = [r['id'] for r in rows if r['observed'] != r['rival']]
    witnesses = [name for name in failures if name not in separates]
    require(witnesses, 'missing failure shared with the rival')
    require(separates, 'inconclusive evidence, collect a distinguishing probe')
    return dict(case=case, source_sha256=sha256(source.encode()).hexdigest(),
                contract=contract, rows=rows, failures=failures,
                witnesses=witnesses, separates=separates)


def compare(record, remeasure, answer, *, line, checks):
    """Check a two-probe diagnosis. A match can go to a person only.

    The trusted caller supplies a fresh measurement and independent ratings for
    the exact answer. An invalid record raises before a decision can be issued.
    """
    before = digest(record)
    fresh = remeasure()
    require(record is not fresh and digest(fresh) == before == digest(record),
            'stale or changed evidence')
    rows = fresh['rows']
    require([r['id'] for r in rows] == ['example', 'A', 'B'] and
            'example' in fresh['witnesses'] and len(fresh['separates']) == 1
            and fresh['separates'][0] in ('A', 'B'), 'ambiguous two-probe comparison')
    require(type(line) is int and line > 0 and type(answer) is dict and
            set(answer) == {'line', 'cause', 'actual', 'expected', 'distinguishes'}
            and type(answer['line']) is int and _text(answer['cause'])
            and answer['distinguishes'] in ('A', 'B') and
            all(type(answer[k]) is list and len(answer[k]) == 2 and all(map(_output, answer[k]))
                for k in ('actual', 'expected')), 'invalid diagnostic reply')
    require(type(checks) is dict and set(checks) == {'mechanism', 'no_edit', 'consistent'}
            and all(type(x) is bool for x in checks.values()), 'independent assessment required')
    reasons = [k for k, ok in checks.items() if not ok]
    if answer['line'] != line:
        reasons.append('line')
    claims = []
    for row, actual, expected in zip(rows[1:], answer['actual'], answer['expected'], strict=True):
        current = actual == row['observed']
        correct = expected == row['required']
        claims.append(dict(id=row['id'], actual=actual, expected=expected,
                           actual_ok=current, expected_ok=correct))
        if not current:
            reasons.append(row['id'] + '.observed')
        if not correct:
            reasons.append(row['id'] + '.required')
    choice = answer['distinguishes']
    choice_ok = choice in fresh['separates']
    if not choice_ok:
        reasons.append('distinguishes')
    implied = [c['id'] for c, row in zip(claims, rows[1:], strict=True)
               if c['actual'] != row['rival']]
    if implied != [choice]:
        reasons.append('choice_conflicts_with_predictions')
    return dict(evidence_sha256=before, answer_sha256=digest(answer),
                claims=claims, choice=choice, choice_ok=choice_ok, predicted_separates=implied,
                supported=choice_ok and all(c['actual_ok'] for c in claims),
                reasons=sorted(reasons), decision='ESCALATE' if reasons else 'OWNER_REVIEW',
                permit_write=False)
