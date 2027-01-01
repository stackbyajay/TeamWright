"""Suggest supervised trials from archived local evidence. Never dispatch work."""
import argparse
import json
from pathlib import Path
import sqlite3

from . import exercises51, registry, routing, transfer_checks
from .engineering import require


_SCOPE = {
    'python-functions': 'One isolated Python function with independent tests.',
    'handoff-source': 'Record a short factual handoff for independent review.',
    'handoff-recipient': 'Use a reviewed handoff on a bounded worked example.',
}
_PHASES = {
    'handoff-source': ('original-induction', 'record'),
    'handoff-recipient': ('control', 'new-induction', 'apply'),
}


def _counts(metrics, size):
    keys = ('planned', 'solved', 'failed', 'ungraded', 'blocked', 'completed',
            'graded', 'attempts', 'timed_out', 'errors')
    require(all(type(metrics[k]) is int and metrics[k] >= 0 for k in keys)
            and metrics['solved'] + metrics['failed'] == metrics['graded'] <= metrics['completed']
            and metrics['completed'] + metrics['timed_out'] + metrics['errors'] == metrics['attempts']
            and metrics['graded'] + metrics['ungraded'] == metrics['planned'] == size
            and metrics['attempts'] + metrics['blocked'] == size, 'inconsistent coding counts')
    return {k: metrics[k] for k in keys}


def _coding(run, observation):
    require(run['kind'] == 'coding' and run['protocol'] == exercises51.VERSION,
            'unknown coding protocol')
    counts = _counts(observation['overall'], 25)
    human = _counts(observation['suites']['HumanEval'], 20)
    mbpp = _counts(observation['suites']['MBPP'], 5)
    require(all(n == human[k] + mbpp[k] for k, n in counts.items()),
            'inconsistent suite counts')
    solved = counts['solved']
    # Preserve the registry's narrow ceiling. Only verified solutions support a trial.
    supports = solved > 0 and observation['guidance'] == 'SUPERVISED_FUNCTION_TRIAL_ONLY'
    if not solved:
        reason = 'No verified solution. A failed or ungraded item gives no credit.'
    elif not supports:
        reason = 'Registry guidance withholds a trial.'
    else:
        reason = 'Verified solutions support a supervised function trial only.'
    return dict(supports_trial=supports, reason=reason, counts=counts)


def _handoff(run, observation):
    require(run['kind'] == 'transfer' and run['protocol'] == transfer_checks.VERSION,
            'unknown transfer protocol')
    task = observation['task']
    result = run['transfer']
    steps = observation['steps']
    names = _PHASES[task]
    require(tuple(step['task'] for step in steps) == names[:len(steps)],
            'unexpected handoff phases')
    outcomes = dict.fromkeys(names, 'NOT_TESTED')
    for step in steps:
        name = step['task']
        outcomes[name] = step['outcome']
        if step['outcome'] != 'PASS':
            continue
        if name.endswith('-induction'):
            require(step['reason'] == 'MATCH', 'inconsistent induction result')
        else:
            expected = 'MISSING' if name == 'control' else 'PASS'
            require(step['response'] == 'RETURNED' and step['observed'] == step['expected'] == expected,
                    'inconsistent transfer result')
    complete = result['source_induction'] is True and result['handoff'] == 'PASS'
    if task == 'handoff-recipient':
        complete = (complete and result['status'] == 'PASS' and result['control'] == 'MISSING'
                    and result['recall'] is True and result['application'] == 'PASS')
    missing = [name for name in names if outcomes[name] != 'PASS']
    supports = (not missing and complete
                and observation['guidance'] == 'SUPERVISED_HANDOFF_TRIAL_ONLY')
    if missing:
        reason = 'Failed or missing checks include ' + ', '.join(missing) + '.'
    elif not supports:
        reason = 'The transfer record does not support a trial for this role.'
    else:
        reason = 'All required checks passed for this role only.'
    return dict(supports_trial=supports, reason=reason, checks=outcomes,
                transfer_status=result['status'])


def advise(db_path, task):
    """Return all exact matches. Registry insertion order carries no ranking or recency."""
    require(isinstance(task, str) and task.strip(), 'provide a task class')
    report = registry.report(db_path)
    require(report['authority'] == 'ADVISORY_ONLY', 'unexpected registry authority')
    groups = {}
    for run in report['runs']:
        for observation in run['observations']:
            if task not in _SCOPE or observation['task'] != task:
                continue
            require(run['source'] == 'OFFLINE_REPLAY' and observation['provider'] == 'ollama',
                    'unsupported evidence source')
            identity = {k: observation[k] for k in
                        ('configuration', 'profile', 'model', 'provider', 'threads')}
            key = identity['configuration']
            require(routing._hex(key), 'invalid configuration')
            if key not in groups:
                groups[key] = dict(identity, evidence=[])
            group = groups[key]
            require(all(group[k] == v for k, v in identity.items()),
                    'configuration has conflicting identities')
            assess = _coding if task == 'python-functions' else _handoff
            group['evidence'].append(dict(record=run['record'], lock=run['lock'],
                                          **assess(run, observation)))

    candidates, held = [], []
    for key in sorted(groups):
        group = groups[key]
        group['evidence'].sort(key=lambda row: row['record'])
        if all(row['supports_trial'] for row in group['evidence']):
            candidates.append(group)
        else:
            held.append(group)
    if candidates:
        decision = 'SUPERVISED_TRIAL_ONLY'
        reason = 'Every matching run supports a trial for each listed candidate. No ranking.'
    elif held:
        decision = 'HOLD'
        reason = 'Each configuration has at least one run without supporting evidence.'
    else:
        decision = 'NEEDS_EVIDENCE'
        reason = 'No matching evidence. Obtain a reviewed test for this exact task class.'
    return dict(task=task, scope=_SCOPE.get(task), decision=decision, reason=reason,
                candidates=candidates, held=held, authority=report['authority'],
                requires=['Current workforce eligibility and skill or trial checks',
                          'Owner approval of the exact plan', 'Independent verification'])


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('registry', type=Path)
    cli.add_argument('task', help='measured classes include ' + ', '.join(_SCOPE))
    args = cli.parse_args()
    try:
        print(json.dumps(advise(args.registry, args.task), indent=2, allow_nan=False))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        cli.error(f'cannot validate task or registry ({type(exc).__name__})')


if __name__ == '__main__':
    main()
