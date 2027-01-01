"""Replay sealed local coding or transfer observations. Never grant skills or call a model."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import median

from . import coding, providers, routing, transfer
from .dialogue import read
from .engineering import digest, require, unique_object


def _profile(config, model):
    """Use the same local contract as benchmark._server, without discovery."""
    target = providers._settings(config)
    require(config.keys() == {'kind', 'model', 'endpoint', 'num_thread', 'timeout', 'max_tokens'}
            and config['kind'] == 'ollama' and target.scheme == 'http'
            and target.hostname == '127.0.0.1' and target.path == '/api/chat'
            and config['timeout'] == 300 and config['max_tokens'] == 256,
            'expected a local benchmark profile')
    require(model.keys() == {'name', 'digest', 'quantization', 'ollama'}
            and model['name'] == config['model'] and routing._hex(model['digest'])
            and all(isinstance(model[k], str) and model[k].strip()
                    for k in ('quantization', 'ollama')), 'incomplete model identity')
    return dict(provider='ollama', model=model, profile=digest(config), threads=config['num_thread'],
                configuration=digest([config, model]))


def _coding_metrics(metrics, rows):
    latency = [r['seconds'] for r in rows if r['response'] == 'RETURNED']
    attempts = sum(r['response'] != 'BLOCKED' for r in rows)
    return dict(**metrics, attempts=attempts, failed=metrics['graded'] - metrics['solved'],
                timed_out=sum(r['response'] == 'TIMEOUT' for r in rows),
                errors=sum(r['response'] == 'ERROR' for r in rows),
                blocked=len(rows) - attempts,
                completion_rate=len(latency) / attempts if attempts else None,
                median_response_seconds=median(latency) if latency else None,
                verified_share=metrics['solved'] / metrics['planned'] if metrics['graded'] else None)


def _coding(folder, spec, dataset):
    identity = _profile(spec['profile'], spec['model'])
    score = coding.verify(folder, dataset)
    require(coding._duration(score['induction_seconds']), 'invalid induction duration')
    require(score['lock'] == digest(spec), 'coding record changed during replay')
    saved = folder / 'score.json'
    if saved.exists():
        require(digest(read(saved)) == digest(score), 'coding replay differs from saved score')
    rows = score['rows']
    overall = _coding_metrics(score['overall'], rows)
    groups = {name: _coding_metrics(m, [r for r in rows if r['task'].startswith(name + '/')])
              for name, m in score['by_suite'].items()}
    observation = dict(**identity, task='python-functions', overall=overall, suites=groups,
                       induction_seconds=score['induction_seconds'],
                       guidance='SUPERVISED_FUNCTION_TRIAL_ONLY' if overall['solved'] else 'HOLD')
    return score['record'], [observation], None


def _transfer_step(row, result):
    task, status, seconds = (row[k] for k in ('task', 'status', 'seconds'))
    require(coding._duration(seconds), 'invalid transfer latency')
    if task in ('original-induction', 'new-induction'):
        # These records carry a decision, not generation counters or raw responses.
        require(status in ('PASS', 'FAIL') and row['proof']['identity']['mode'] == 'PROVIDER',
                'invalid induction evidence')
        return dict(task=task, outcome=status, reason=row['proof']['reason'], seconds=seconds,
                    generated=None, tokens_per_second=None)
    require(status in ('RETURNED', 'ERROR', 'TIMEOUT'), 'unexpected transfer status')
    raw = row['reply'] if status == 'RETURNED' else None
    tokens, speed = None, None
    if raw is not None:
        tokens, ns = raw['eval_count'], raw.get('eval_duration')
        require(type(tokens) is int and raw['done_reason'] in ('stop', 'length')
                and raw['model'] == row['request']['model'], 'invalid transfer response')
        if type(ns) is int and 0 < ns < 10**15:
            speed = tokens * 1e9 / ns
    key = {'apply': 'application', 'record': 'handoff', 'control': 'control'}[task]
    actual = result[key]
    # A correct numerical guess without the facts fails the abstention test.
    expected = 'MISSING' if task == 'control' else 'PASS'
    passed = actual == expected
    outcome = 'UNVERIFIED' if actual == 'UNVERIFIED' else ('PASS' if passed else 'FAIL')
    return dict(task=task, response=status, observed=actual, expected=expected, outcome=outcome,
                seconds=seconds, generated=tokens, tokens_per_second=speed)


def _transfer(folder, spec):
    require(len(spec['profiles']) == len(spec['models']) == 2, 'expected two local profiles')
    identities = [_profile(p, m) for p, m in zip(spec['profiles'], spec['models'])]
    receipt = read(folder / 'receipt.json')
    result = transfer.verify(folder)
    rows = [read(folder / (name + '.json')) for name in spec['phases'][:result['requests']]]
    require(receipt == dict(lock=digest(spec), rows=digest(rows), summary=result),
            'transfer changed during replay')
    observed = []
    for identity, task, subset in zip(identities, ('handoff-source', 'handoff-recipient'),
                                      (rows[:2], rows[2:])):
        if not subset:
            continue
        steps = [_transfer_step(r, result) for r in subset]
        passed = result['handoff'] == 'PASS' if task == 'handoff-source' else result['status'] == 'PASS'
        observed.append(dict(**identity, task=task, steps=steps,
                             guidance='SUPERVISED_HANDOFF_TRIAL_ONLY' if passed else 'HOLD'))
    return receipt['rows'], observed, result


def _save(db_path, entry):
    """The same raw observation cannot create a second score, even under a new path."""
    key, seal = entry['record'], digest(entry)
    with closing(sqlite3.connect(db_path, timeout=10)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table'").fetchone():
            db.execute('CREATE TABLE registry_v1(record TEXT PRIMARY KEY, payload TEXT NOT NULL, '
                       'seal TEXT NOT NULL)')
        require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='registry_v1'")
                .fetchone(), 'choose a dedicated registry database')
        previous = db.execute('SELECT payload,seal FROM registry_v1 WHERE record=?', (key,)).fetchone()
        if previous:
            require(seal == previous[1] == digest(json.loads(previous[0], object_pairs_hook=unique_object)),
                    'record drift or conflicting result, preserving original entry')
            return 'UNCHANGED'
        db.execute('INSERT INTO registry_v1 VALUES (?,?,?)',
                   (key, json.dumps(entry, sort_keys=True, allow_nan=False), seal))
        return 'ADDED'


def ingest(db_path, kind, folder, dataset=None):
    folder = Path(folder)
    require(kind in ('coding', 'transfer') and (kind == 'coding') == (dataset is not None),
            'coding requires the dataset, transfer takes no dataset')
    spec = read(folder / 'lock.json')['plan']
    if kind == 'coding':
        record, observations, result = _coding(folder, spec, Path(dataset))
    else:
        record, observations, result = _transfer(folder, spec)
    entry = dict(record=record, lock=digest(spec), protocol=spec['version'], kind=kind,
                 source='OFFLINE_REPLAY', observations=observations, transfer=result,
                 cost=dict(approved_paid_calls=0, billed_usd=None, host_cost_usd=None))
    return dict(status=_save(db_path, entry), record=record, lock=entry['lock'])


def report(db_path):
    entries = []
    with closing(sqlite3.connect(Path(db_path).resolve().as_uri() + '?mode=ro', uri=True)) as db:
        for key, payload, seal in db.execute('SELECT * FROM registry_v1 ORDER BY rowid'):
            entry = json.loads(payload, object_pairs_hook=unique_object)
            require(entry['record'] == key and digest(entry) == seal, 'registry entry changed')
            entries.append(entry)
    return dict(records=len(entries), runs=entries, authority='ADVISORY_ONLY')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='kind', required=True)
    for kind in ('coding', 'transfer', 'show'):
        parser = sub.add_parser(kind)
        parser.add_argument('registry', type=Path)
        if kind != 'show':
            parser.add_argument('folder', type=Path)
        if kind == 'coding':
            parser.add_argument('--dataset', type=Path, required=True)
    args = cli.parse_args()
    try:
        data = report(args.registry) if args.kind == 'show' else ingest(
            args.registry, args.kind, args.folder, getattr(args, 'dataset', None))
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
        cli.error(f'cannot validate evidence or registry ({type(exc).__name__})')
    print(json.dumps(data, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
