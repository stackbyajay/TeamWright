"""Decision rules for bounded, independently reviewed engineering repairs."""
from .engineering import require
from .repair import assess_trace


def diagnosis_gate(example, response, *, cause_verified):
    """A correct trace is necessary. A separate reviewer judges the explanation."""
    require(type(cause_verified) is bool, 'explicit reviewer decision required')
    match = assess_trace(example, response)
    return dict(trace=match, cause_verified=cause_verified,
                permit_write=match['matches'] and cause_verified)


def verdict(baseline, measured, independent, *, linear, correct):
    """Compare every method (including integration) with a second runner and the starter."""
    require(type(linear) is type(correct) is bool, 'explicit code review required')
    require(measured == independent and measured.keys() == baseline.keys()
            and 'integrated' in measured and len(measured) >= 3, 'different verifier or suites')
    restored, regressions, failures = [], [], []
    for suite, cases in baseline.items():
        require(cases and cases.keys() == measured[suite].keys(), 'case inventory changed')
        for key, old in cases.items():
            new = measured[suite][key]
            require(old in ('PASS', 'FAIL', 'ERROR') and new in ('PASS', 'FAIL', 'ERROR'),
                    'incomplete case evidence')
            name = suite + '/' + key
            if old == 'PASS' and new != 'PASS':
                regressions.append(name)
            if old != 'PASS' and new == 'PASS':
                restored.append(name)
            if new != 'PASS':
                failures.append(name)
    return dict(regressions=sorted(regressions), restored=sorted(restored),
                failures=sorted(failures), linear=linear, correct=correct,
                qualified=linear and correct and not failures)


def route(attempt, qualified):
    require(type(attempt) is int and attempt in (1, 2) and type(qualified) is bool,
            'invalid decision or attempt')
    if qualified:
        return 'OWNER_REVIEW'
    return 'RETRY' if attempt == 1 else 'ESCALATE'


def audit_cases(report, baseline):
    """Recompute the independent runner's totals and changes from individual outcomes."""
    observed = report['cases']
    require(report['valid'] is True and observed.keys() == baseline.keys(), 'wrong QA inventory')
    counts = dict(PASS=0, FAIL=0, ERROR=0, NOT_TESTED=0)
    restored, lost = {}, {}
    for label, row in observed.items():
        original = baseline[label]
        require(row and row.keys() == original.keys(), 'wrong QA case IDs')
        for value in row.values():
            require(value in ('PASS', 'FAIL', 'ERROR'), 'incomplete QA case')
            counts[value] += 1
        old = {k for k, v in original.items() if v == 'PASS'}
        new = {k for k, v in row.items() if v == 'PASS'}
        restored[label] = sorted(new - old)
        lost[label] = sorted(old - new)
    require(counts == report['counts'] and all(type(n) is int for n in report['counts'].values())
            and report['regressions'] == lost and report['restored'] == restored,
            'unreliable verifier changes or totals')


def audit_suites(rows, reference, files_digest):
    """A matching count cannot override a blocked integration or an incomplete control."""
    require(rows.keys() == reference.keys(), 'missing raw suite')
    for key, row in rows.items():
        good = reference[key]
        require(row.get('status') in ('PASS', 'FAIL', 'ERROR')
                and row.get('runner_exit') == 0 and row['source'] == files_digest
                and row['suite'] == good['suite'] and row['ran'] == good['ran']
                and row['ids'] == row['baseline_ids'] == good['ids']
                and row['subtests'] == row['baseline_subtests'] == good['subtests']
                and not any(row[k] for k in ('expected', 'unexpected', 'skipped')),
                'blocked or incomplete execution')
        failures, errors = set(row['failed_ids']), set(row['error_ids'])
        require(row['failures'] == len(failures) == len(row['failed_ids'])
                and row['errors'] == len(errors) == len(row['error_ids'])
                and failures.isdisjoint(errors) and (failures | errors) <= set(row['ids']),
                'inconsistent raw counts')
        expected = 'ERROR' if row['errors'] else 'FAIL' if row['failures'] else 'PASS'
        require(row['status'] == expected, 'contradictory raw status')
