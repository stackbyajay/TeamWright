"""Test a reviewer's prediction before permitting an offline repair assessment."""
import re

from . import fault_trace, review_study as study
from .engineering import require
from .repair_cycle import _actor
from .repair_team import _check, _pin


def _proposal(task, suite, *, packet_id, worker, started_ns, finished_ns):
    _check(task, 'packet_id', packet_id)
    require(task['stage'] in study.STAGES[1:] and task.get('draft'), 'need an issued review')
    return study.receipt(task, suite, expected=packet_id, worker=worker,
                         started_ns=started_ns, finished_ns=finished_ns)


def probe(task, suite, *, trusted, packet_id, worker, started_ns, finished_ns):
    """Run only against the issued draft. Store the full test privately before revision."""
    require(trusted is True, 'explicit trust required')
    test = _proposal(task, suite, packet_id=packet_id, worker=worker,
                     started_ns=started_ns, finished_ns=finished_ns)
    results = fault_trace.trace_probe(task['draft'], suite)
    return _pin(dict(test=test, observed=results), 'probe_id')


def record_revision(task, source, *, probe_id, packet_id, worker, started_ns, finished_ns):
    """Record the issued test ID as part of the revision, even for a clean draft."""
    require(type(probe_id) is str and re.fullmatch('[0-9a-f]{64}', probe_id), 'invalid probe ID')
    entry = _proposal(task, source, packet_id=packet_id, worker=worker,
                      started_ns=started_ns, finished_ns=finished_ns)
    entry.pop('receipt_id')
    return _pin(dict(entry, probe_id=probe_id), 'receipt_id')


def _inputs(root, registry, name, arm, first, record, revision, *,
            study_id, first_id, probe_id, revision_id):
    row = study._case(registry, name, study_id)
    _check(first, 'receipt_id', first_id)
    _check(record, 'probe_id', probe_id)
    _check(revision, 'receipt_id', revision_id)
    require(arm in study.STAGES[1:], 'need a review arm')
    files = study._files(root, name)
    require(row['hashes'] == {k: study._hash(v) for k,v in files.items()}, 'changed project')
    study._verify_receipt(first, study._packet(files, study_id, name, 'first', None))
    task = study._packet(files, study_id, name, arm, first)
    test = record['test']
    study._verify_receipt(test, task)
    bound = record_revision(task, revision['source'], probe_id=probe_id, packet_id=task['packet_id'],
                            worker=revision['worker'], started_ns=revision['started_ns'],
                            finished_ns=revision['finished_ns'])
    require(revision == bound, 'revision must match the issued probe')
    require(test['worker'] == revision['worker'] and
            (_actor(first['worker']) == _actor(test['worker'])) == (arm == 'solo'),
            'wrong reviewer')
    require(first['finished_ns'] <= test['started_ns'] and
            test['finished_ns'] <= revision['started_ns'], 'probe must precede the revision')
    require(test['source'].strip() != files['suite'].strip(), 'need an independent test')
    return row, files


def _replay(files, suite, sources, expected):
    # Use only validated strings. A second run of identical bytes must agree.
    require(fault_trace.trace_solution(files['starter'], files['suite']) == expected,
            'historical starter drift')
    runs = {}
    for key, trace, checks in [('registered', fault_trace.trace_solution, files['suite']),
                               ('probe', fault_trace.trace_probe, suite)]:
        outcomes = {}
        known = {files['starter']: expected} if key == 'registered' else {}
        for label, source in sources.items():
            options = {'control': True} if key == 'probe' and label == 'reference' else {}
            result = trace(source, checks, **options)
            require(result and known.setdefault(source, result) == result,
                    'same source changed outcome')
            require(label == 'reference' or result.keys() == outcomes['reference'].keys(),
                    'test inventory changed')
            outcomes[label] = result
        runs[key] = outcomes
    require(all(runs['registered']['reference'].values()) and
            runs['registered']['reference'].keys() == expected.keys(), 'changed control')
    return runs['registered'], runs['probe']


def _lost(before, after):
    return sum(ok and not after[k] for k, ok in before.items())


def resolve(root, registry, name, arm, first, record, revision, *, trusted,
            study_id, first_id, probe_id, revision_id):
    """Validate one review without changing a prior study, rating or approval."""
    require(trusted is True, 'explicit trust required')
    row, files = _inputs(root, registry, name, arm, first, record, revision,
                         study_id=study_id, first_id=first_id, probe_id=probe_id,
                         revision_id=revision_id)
    test = record['test']
    sources = dict(reference=files['reference'], draft=first['source'], revised=revision['source'])
    base, checks = _replay(files, test['source'], sources, row['original'])
    observed = checks['draft']
    replay = _pin(dict(test=test, observed=observed), 'probe_id')
    require(replay == record, 'draft probe did not reproduce')
    valid = all(checks['reference'].values())
    red = not all(observed.values())
    confirmed = valid and red
    prior_failed = not all(base['draft'].values())
    missed = prior_failed and not confirmed
    changed = sources['draft'] != sources['revised']
    regressions = _lost(base['draft'], base['revised'])
    review_bytes = len(test['source'].encode()) + len(revision['source'].encode())
    review_ms = (revision['finished_ns'] - test['started_ns'] + 999999) // 1000000
    initial_bytes = len(first['source'].encode())
    initial_ms = (first['finished_ns'] - first['started_ns'] + 999999) // 1000000
    over = (max(initial_bytes, review_bytes) > registry['stage_bytes'] or
            max(initial_ms, review_ms) > registry['stage_ms'])
    reasons = []
    for blocked, reason in (
        (not valid, 'probe_rejects_reference'), (missed, 'missed_registered_defect'),
        (changed and not confirmed, 'edit_without_reproduction'),
        (regressions > 0, 'registered_regression'),
        (not all(base['revised'].values()), 'registered_failure'),
        (not all(checks['revised'].values()), 'probe_failure'), (over, 'over_budget')):
        if blocked:
            reasons.append(reason)
    return _pin(dict(case=name, arm=arm, study_id=study_id, first_id=first_id,
                     probe_id=probe_id, revision_id=revision_id,
                     status='HOLD' if reasons else ('REPAIRED' if confirmed else 'NO_FAILURE_OBSERVED'),
                     reasons=reasons, registered_methods=len(row['original']),
                     draft_failures=sum(not v for v in base['draft'].values()),
                     remaining_failures=sum(not v for v in base['revised'].values()),
                     probe_methods=len(observed), probe_failures=sum(not v for v in observed.values()),
                     confirmed=confirmed, missed=missed, rejects_reference=not valid,
                     changed=changed, regressions=regressions, over_budget=over,
                     review_bytes=review_bytes, review_ms=review_ms,
                     total_bytes=initial_bytes+review_bytes, total_ms=initial_ms+review_ms,
                     provider_calls=0, rescored=False), 'resolution_id')
