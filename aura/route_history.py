"""Export compact task-level evidence from a replayed, local capability registry."""
import argparse
import json
from pathlib import Path
import sqlite3

from . import model_advice, providers, registry, routing
from .engineering import digest, require

_FIELDS = {'configuration', 'profile', 'provider', 'model', 'task', 'record',
           'verdict', 'solved', 'planned'}
_TRIAL = 'SUPERVISED_TRIAL_ONLY'


def validate(rows):
    """Check the projection on a trusted host. No award, execution or network access."""
    require(type(rows) is list, 'route history must be an array')
    identities, models, records = {}, {}, {}
    for row in rows:
        require(type(row) is dict and row.keys() == _FIELDS, 'invalid route history fields')
        config, profile, record = (row[k] for k in ('configuration', 'profile', 'record'))
        require(all(routing._hex(key) for key in (config, profile, record)),
                'invalid route history fingerprint')
        model, task, verdict = row['model'], row['task'], row['verdict']
        require(row['provider'] == 'ollama' and providers._model_name(model)
                and type(task) is str and task in model_advice._SCOPE
                and verdict in (_TRIAL, 'HOLD'), 'unsupported route history')
        providers._ollama_name(model)
        require(identities.setdefault(config, profile) == profile
                and models.setdefault(profile, model) == model, 'conflicting route identity')
        solved, planned = row['solved'], row['planned']
        coding = task == 'python-functions'
        require(type(planned) is int and type(solved) is int and planned == (25 if coding else 1)
                and 0 <= solved <= planned and (verdict == 'HOLD' or solved > 0)
                and (coding or solved == int(verdict == _TRIAL)), 'invalid route history counts')
        # One transfer run can produce two distinct role observations.
        seen = records.setdefault(record, {})
        require(task not in seen and (not seen or (not coding and 'python-functions' not in seen
                and all(o['model'] != model for o in seen.values()))),
                'duplicate or conflicting route history record')
        seen[task] = row
        if len(seen) == 2:
            require(seen['handoff-source']['verdict'] == _TRIAL,
                    'recipient recorded after failed source')


def _transfer_summary(run):
    """Match the compact stage observations to the original transfer stopping rules."""
    steps = [step for obs in run['observations'] for step in obs['steps']]
    by_name = {s['task']: s for s in steps}
    induction = by_name.get('original-induction', {}).get('outcome') == 'PASS'
    recall = by_name.get('new-induction', {}).get('outcome') == 'PASS'
    handoff, control, applied = [by_name.get(name, {}).get('observed', 'NOT_TESTED')
                                 for name in ('record', 'control', 'apply')]
    count = 1 if not induction else 2 if handoff != 'PASS' else 4 if not recall else 5
    require(count == len(steps) and [s['task'] for s in steps] ==
            ['original-induction', 'record', 'control', 'new-induction', 'apply'][:count],
            'unexpected transfer length or order')
    points, status = None, 'BLOCKED'
    if applied in ('PASS', 'FAIL', 'MISSING'):
        points = 10 if applied == 'PASS' else 0
        status = 'INCONCLUSIVE' if control != 'MISSING' else ('PASS' if points else 'FAIL')
    expected = dict(requests=count, source_induction=induction, recall=recall, handoff=handoff,
                    control=control, application=applied, applied_points=points, status=status)
    require(digest(expected) == digest(run['transfer']), 'inconsistent transfer summary')


def history(path):
    """Read one snapshot. Preserve holds alongside positive results from other runs."""
    report = registry.report(path)
    require(report['authority'] == 'ADVISORY_ONLY', 'unexpected registry authority')
    rows, identities, aliases, threads = [], {}, {}, {}
    for run in report['runs']:
        observations = run['observations']
        require(run['source'] == 'OFFLINE_REPLAY' and type(observations) is list
                and [o['task'] for o in observations] in (
                    ['python-functions'], ['handoff-source'], ['handoff-source', 'handoff-recipient']),
                'unexpected archived observations')
        if run['kind'] == 'transfer':
            _transfer_summary(run)
        if len(observations) == 2:
            require(observations[0]['model']['digest'] != observations[1]['model']['digest'],
                    'transfer requires two distinct model binaries')
        for obs in observations:
            config, profile = obs['configuration'], obs['profile']
            model, count = obs['model'], obs['threads']
            require(routing._hex(config) and routing._hex(profile) and type(count) is int and count > 0
                    and type(model) is dict and model.keys() == {'name', 'digest', 'ollama', 'quantization'}
                    and routing._hex(model['digest'])
                    and all(isinstance(model[k], str) and model[k].strip()
                            for k in ('ollama', 'quantization')), 'invalid archived model')
            identity = (profile, digest(model))
            require(identities.setdefault(config, identity) == identity
                    and aliases.setdefault(identity, config) == config
                    and threads.setdefault(profile, count) == count, 'conflicting archived identity')
            coding = obs['task'] == 'python-functions'
            assess = model_advice._coding if coding else model_advice._handoff
            result = assess(run, obs)
            trial = result['supports_trial']
            rows.append(dict(configuration=config, profile=profile, provider=obs['provider'],
                             model=model['name'], task=obs['task'], record=run['record'],
                             verdict=_TRIAL if trial else 'HOLD',
                             solved=result['counts']['solved'] if coding else int(trial),
                             planned=result['counts']['planned'] if coding else 1))
    validate(rows)
    return sorted(rows, key=lambda row: (row['configuration'], row['task'], row['record']))


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('registry', type=Path)
    args = cli.parse_args(argv)
    try:
        print(json.dumps(history(args.registry), indent=2, allow_nan=False))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, RecursionError) as exc:
        cli.error(f'cannot validate route history ({type(exc).__name__})')


if __name__ == '__main__':
    main()
