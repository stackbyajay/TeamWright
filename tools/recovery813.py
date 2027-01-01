"""Offline interruption drill for D001-03. Run on Linux with python3 -B -m tools.recovery813.

A synthetic worker journals fixture events and records simulated dispatches locally.
Only the child process is killed. The parent rereads the checkout and journal from
disk before admitting any transition. This tests replay after a process loss on
one host. It cannot establish remote billing, host reboot or provider recovery.
"""
from contextlib import closing
import json
import os
from multiprocessing import get_context
from pathlib import Path
import signal
from tempfile import TemporaryDirectory

from aura.engineering import digest, require, unique_object
from aura.protocol813 import context, event, replay
from tests.test_protocol813 import TASK, fixture


_FILES = {'revision': 'tree', 'oracle': 'oracle', 'environment': 'python', 'task': TASK}
_RESERVE = {'reserve_diagnosis': 'diagnose', 'reserve_repair': 'repair'}


def _write(path, value, mode='x'):
    with path.open(mode, encoding='utf-8') as f:
        f.write(json.dumps(value, sort_keys=True) + '\n')
        f.flush()
        os.fsync(f.fileno())


def _read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique_object)


def _rows(path):
    return [json.loads(line, object_pairs_hook=unique_object)
            for line in path.read_bytes().splitlines()]


def _checkout(root):
    return {k: _read(root / k) for k in _FILES}


def _load(root):
    data = _checkout(root)
    trusted = _read(root / 'plan')
    require(trusted == fixture()['plan'], 'plan drift')
    return dict(plan=trusted, current=context(data['task'], **{
        k: digest(data[k]) for k in ('revision', 'oracle', 'environment')}),
        events=_rows(root / 'journal'), measured=_read(root / 'measurements'))


def _append(root, row):
    saved = _load(root)
    saved['events'].append(row)
    result = replay(**saved)  # Reject an invalid transition before either append.
    _write(root / 'journal', row, 'a')
    if row['kind'] in _RESERVE:
        _write(root / 'simulated', _RESERVE[row['kind']], 'a')
    return result


def _worker(root, count, ready):
    # This is a scripted journal, never an executable submission or an API client.
    sample = fixture()
    for key, value in _FILES.items():
        _write(root / key, value)
    _write(root / 'plan', sample['plan'])
    _write(root / 'measurements', sample['measured'])
    for name in ('journal', 'simulated'):
        (root / name).touch(exist_ok=False)
    for row in sample['events'][:count]:
        state = _append(root, row)
    directory = os.open(root, os.O_DIRECTORY | os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    ready.send(state)
    signal.pause()


def _interrupt(root, count):
    ctx = get_context('fork')
    reader, writer = ctx.Pipe(duplex=False)
    child = ctx.Process(target=_worker, args=(root, count, writer))
    with reader, writer, closing(child):
        child.start()
        try:
            writer.close()
            require(reader.poll(15), 'child did not confirm durable checkpoint')
            saved = reader.recv()
        finally:
            if child.is_alive():
                child.kill()
            child.join(5)
        require(child.exitcode == -signal.SIGKILL, 'interruption not observed')
    require(saved == replay(**_load(root)), 'checkpoint did not survive interruption')
    return saved


def _reject(root, row, message):
    journal = (root / 'journal').read_bytes()
    dispatched = (root / 'simulated').read_bytes()
    try:
        _append(root, row)
    except ValueError as error:
        require(str(error) == message, 'unexpected rejection reason')
    else:
        raise AssertionError('invalid event admitted')
    require((root / 'journal').read_bytes() == journal and
            (root / 'simulated').read_bytes() == dispatched, 'rejection changed history')


def _case(root, count, edit):
    sample = fixture()
    steps = sample['events']
    saved = _interrupt(root, count)
    before = _rows(root / 'simulated')
    require(before == (['diagnose'] if count < 7 else ['diagnose', 'repair']),
            'unexpected initial dispatches')
    require(_rows(root / 'journal') == steps[:count], 'unexpected initial events')
    if edit:
        value = dict(TASK, contract='Changed by operator') if edit == 'task' else 'Edited by operator'
        _write(root / edit, value, 'w')
        expected = dict(_FILES, **{edit: value})
        require(_checkout(root) == expected, 'edit did not persist')
        _reject(root, steps[count], 'context changed, hold for replanning')
        require(_checkout(root) == expected, 'reopen overwrote operator changes')
        outcome = 'REPLAN_REQUIRED'
        expected_calls = before
    elif count in (1, 7):
        last = steps[count - 1]
        _reject(root, last, 'unexpected event order')
        _append(root, event(sample['plan'], last['actor'], 'uncertain', digest(last)))
        _reject(root, last, 'ambiguous or late event')
        _reject(root, steps[count], 'ambiguous or late event')
        state = replay(**_load(root))
        require(state['status'] == 'UNCERTAIN_SPENT' and state['diagnosis_reserved']
                and state['repair_reserved'] == (count == 7), 'lost spent reservation')
        outcome = state['status']
        expected_calls = before
    else:
        for step in steps[count:]:
            _append(root, step)
        outcome = replay(**_load(root))['status']
        require(outcome == 'OWNER_REVIEW' and _rows(root / 'journal') == steps,
                'unchanged checkpoint failed to resume exactly once')
        expected_calls = ['diagnose', 'repair']
    after = _rows(root / 'simulated')
    require(after == expected_calls and len(set(after)) == len(after), 'repeated dispatch')
    return dict(checkpoint=saved['status'], edit=edit, outcome=outcome,
                simulated_dispatches=after, repeats=len(after) - len(set(after)))


def exercise():
    # Six events means both reviewers have revealed their decisions. Nine events
    # means a verifier has already accepted the submitted source but no lead has signed.
    scenarios = [(n, None) for n in (1, 6, 7, 9)] + [
        (n, field) for n in (6, 9) for field in _FILES]
    results = []
    for count, edit in scenarios:
        with TemporaryDirectory(prefix='tw813-recovery-') as tmp:
            results.append(_case(Path(tmp), count, edit))
    totals = {state: sum(row['outcome'] == state for row in results)
              for state in ('REPLAN_REQUIRED', 'UNCERTAIN_SPENT', 'OWNER_REVIEW')}
    require(totals == dict(REPLAN_REQUIRED=8, UNCERTAIN_SPENT=2, OWNER_REVIEW=2),
            'unexpected recovery outcomes')
    return dict(mode='OFFLINE_SYNTHETIC_PROCESS_INTERRUPTION', provider_calls=0,
                child_interruptions=len(results), outcomes=totals,
                repeat_dispatches=sum(row['repeats'] for row in results), cases=results)


if __name__ == '__main__':
    print(json.dumps(exercise(), sort_keys=True, indent=2))
