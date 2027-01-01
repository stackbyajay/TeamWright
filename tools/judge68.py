"""Rebuild paired requests and assess explicitly inspected candidates offline."""
from pathlib import Path
from hashlib import sha256
import json

from aura import handoff68 as task, position_checks
from aura.engineering import require, digest
from tools import handoff68 as run, judge66, judge67


def ledger(home, approval, *, run=run, task=task):
    plan = run.frozen(home)
    require(run.read(home/'lock.json') == dict(approval=approval, plan=run.PLAN), 'scope mismatch')
    files = list((home/'calls').iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in files), 'bad entry')
    inventory = {p.name:run.sha(p) for p in files}
    require(inventory == run.read(home/'closed.json'), 'changed receipts')
    decisions, handoffs = run.verified(home)
    calls, names, repairs, last = [], set(), {}, 0
    for key, decision in decisions.items():
        if decision['status'] == 'PASS':
            require(not position_checks.explain(plan['cases'][key], decision['answer']),
                    'contradictory positions')
    for lane, stage in run.sequence(handoffs):
        paths = run.panel(home, lane, stage)
        names.update(path.name for path in paths if path.exists())
        req, raw, meter = paths
        start = run.read(req)['started_ns']
        mark = run.read(meter)
        require(start >= last-1_000_000, 'overlap or reordered')
        last = start + round(mark['elapsed_seconds'] * 10**9)
        calls.append(dict(lane=lane, stage=stage, **{k:mark[k] for k in
                          ['status','elapsed_seconds','output_tokens','prompt_tokens','at_token_ceiling']}))
        if stage == 'diagnosis':
            continue
        handoff = handoffs[lane[0]]
        status, value = run.recorded(home, lane, stage, handoff)
        entry = dict(status=status, handoff=digest(handoff))
        repairs[lane] = entry
        if status != 'OK':
            continue
        try:
            source = task.materialize(plan, lane, handoff, value)
            require(source != plan['cases'][lane[0]]['broken'], 'unchanged')
        except (ValueError, TypeError, RecursionError):
            entry['status'] = 'INVALID_EDIT'
        else:
            entry.update(source=source, source_sha256=sha256(source.encode()).hexdigest())
    require(set(inventory) == names and len(calls) <= plan['max_calls'], 'unaccounted request')
    return dict(diagnoses=decisions, repairs=repairs, calls=calls)


def prepare(home, approval, *, run=run, task=task):
    """Write review copies only. An operator must inspect them before any execution."""
    proposals = ledger(home, approval, run=run, task=task)['repairs']
    path = home/'candidates'
    path.mkdir()
    for lane, info in proposals.items():
        if 'source' in info:
            with (path/(lane+'.py')).open('xb') as file:
                file.write(info['source'].encode())
    return {lane:info.get('source_sha256') for lane,info in proposals.items()}


def totals(rows):
    costs = {k:sum(r[k] for r in rows) if all(type(r[k]) is int for r in rows) else None
             for k in ('prompt_tokens','output_tokens')}
    return dict(calls=len(rows), seconds=round(sum(r['elapsed_seconds'] for r in rows),4), **costs)


def audit(home, *, run=run, task=task):
    inspection = run.read(home/'inspection.json')
    require(set(inspection) == {'approval','pins','closed_sha256'}, 'invalid review')
    require(inspection['closed_sha256'] == run.sha(home/'closed.json'), 'closure changed')
    pins = inspection['pins']
    plan = run.frozen(home)
    results = ledger(home, inspection['approval'], run=run, task=task)
    repairs = results['repairs']
    require(set(repairs) == set(pins), 'inspection inventory differs')
    folder = home/'candidates'
    expected = {s+'.py' for s,v in repairs.items() if 'source' in v}
    require(not folder.is_symlink() and {p.name for p in folder.iterdir()} == expected, 'file inventory')
    pending = []
    for lane, item in repairs.items():
        if 'source' not in item:
            require(pins[lane] is None, 'invalid submission')
            continue
        source = item.pop('source')
        path = folder/(lane+'.py')
        require(path.is_file() and not path.is_symlink() and path.read_bytes() == source.encode(),
                'candidate differs from recorded edit')
        if pins[lane] is None:
            item.update(status='INSPECTION_FAILED')
            continue
        require(item['source_sha256'] == pins[lane], 'uninspected candidate')
        pending.append((lane, source))
    # Validate the complete inventory before entering the existing restricted evaluators.
    for lane, source in pending:
        diagnosis = results['diagnoses'][lane[0]]['answer']
        gate = judge66.integrate_pcm(plan['helpers'], diagnosis, source)
        recordings = judge67.recording_tests(plan, lane[0], source)
        passed = gate['status'] == recordings['status'] == 'PASS'
        repairs[lane].update(gate=gate, recordings=recordings, status='PASS' if passed else 'FAIL')
    results['shared'] = totals([c for c in results['calls'] if c['stage']=='diagnosis'])
    results['by_arm'] = {}
    for arm in ('slot','free'):
        lanes = [s for s in repairs if s.endswith('-'+arm)]
        costs = totals([c for c in results['calls'] if c['lane'] in lanes])
        results['by_arm'][arm] = dict(assigned=len(task.CASES), eligible=len(lanes),
                  gate_passes=sum(repairs[k]['status']=='PASS' for k in lanes), **costs)
    return results


if __name__ == '__main__':
    import sys
    print(json.dumps(audit(Path(sys.argv[1])), sort_keys=True, indent=2))
