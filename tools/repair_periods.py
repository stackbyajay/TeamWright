"""Drive the three trusted operator-repair exercises through the actual queue."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import tempfile

from aura import adapter_runtime, application, dialogue, manager, repair_queue
from aura.engineering import digest, require
from aura.queue import Queue
from tools.period_demo import PROJECT, prepare_examples

ROOT = PROJECT.parents[1]
FAULTS = {
    'a': ('period_log.py', '0 <= seq', '0 < seq'),
    'b': ('period_stats.py', '>= _HALF_RANGE', '> _HALF_RANGE'),
    'c': ('period_report.py', 'len(argv) !=', 'len(argv) =='),
}


def challenge(name):
    """Prepare a seeded draft outside the worker. The worker sees no answer key."""
    filename, good, broken = FAULTS[name]
    original = (PROJECT / 'solution' / filename).read_text(encoding='utf-8')
    require(original.count(good) == 1, 'fixture no longer matches the experiment')
    tests = (PROJECT / 'debug' / (filename + '.in')).read_text(encoding='utf-8')
    return {filename: original.replace(good, broken)}, {'test_public.py': tests}


def start(root):
    root.mkdir(mode=0o700)
    run = root / 'run'
    run.mkdir(mode=0o700)
    project = prepare_examples(run / 'example')
    plan = dialogue.begin(run, project)
    require(plan['status'] == 'AWAITING_CONFIRMATION', 'planning blocked')
    dialogue.respond(run, 'yes', fixture=True)
    (root / 'attempts').mkdir()


def _script(root):
    # The owner runs in a different process in a temporary directory. Exclusive
    # creation makes even a second invocation that never submits detectable.
    return f"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, {str(ROOT)!r})
from aura.debug_worker import solve
root = Path({str(root)!r})
job = json.load(sys.stdin)
with (root / 'attempts' / job['task']).open('x') as counter:
    counter.write(job['packet']['ticket'])
def failed(ids):
    if job['task'] == 'a' and (root / 'hold-worker').exists():
        with (root / 'at-worker').open('x') as marker:
            json.dump(ids, marker)
        while (root / 'hold-worker').exists():
            time.sleep(.02)
print(json.dumps(solve(job['packet'], on_failure=failed)))
""".encode()


def _pause(root, point):
    # Only the isolated qualification supervisor creates these test barriers.
    import time
    flag = root / ('hold-' + point)
    if flag.exists():
        (root / ('at-' + point)).touch(exist_ok=False)
        while flag.exists():
            time.sleep(.02)


def _publish(root, run):
    """Rebuild privately and compare every byte on a retry after publication."""
    target = root / 'periods.zip'
    with tempfile.TemporaryDirectory(dir=root) as tmp:
        staged = Path(tmp) / 'result.zip'
        report = application.package(run / 'example', run, staged, trusted=True)
        del report['archive']
        try:
            os.link(staged, target)
        except FileExistsError:
            require(manager.matches(target, staged.read_bytes()), 'different delivery already present')
    return report


def reconcile(root):
    """Bind recorded answers to the replayed results and the accepted queue proposals."""
    run = root / 'run'
    db = run / 'run.db'
    state = Queue(db).snapshot()
    require(state['state'] == 'READY_FOR_REVIEW' and state['joins'] == 1
            and set(state['tasks']) == set(FAULTS), 'missing integrated repair')
    for kind in ('CLAIM', 'PICKUP', 'SUBMIT', 'CHECK', 'CHECKED'):
        require(sorted(e['task'] for e in state['events'] if e['action'] == kind) == sorted(FAULTS),
                'missing or duplicate queue operation')
    calls = adapter_runtime.records(db)
    require([c['task'] for c in calls] == list(FAULTS)
            and all(c['status'] == 'DONE' for c in calls), 'unexpected adapter history')
    require({p.name for p in (root / 'attempts').iterdir()} == set(FAULTS), 'invocation count changed')
    repairs = {}
    for call in calls:
        name = call['task']
        task = state['tasks'][name]
        ticket = task['ticket']
        worker = 'debug-' + name
        key = digest([state['id'], name, ticket, worker])
        require(call['key'] == key and call['agent'] == task['worker'] == worker
                and manager.matches(root / 'attempts' / name, ticket.encode()), 'invocation changed')
        (_, role, result), = adapter_runtime.saved_answers(db, [key])
        require(role == 'developer'
                and result['proposal'] == task['proposal']
                and manager.matches(run / 'debug' / (name + '.json'), manager.encoded(result)),
                'repair evidence disagrees with replay')
        repairs[FAULTS[name][0]] = result['evidence']
    return repairs


def resume(root, *, trusted):
    require(trusted is True, 'trusted code only')
    root = root.resolve()
    run = root / 'run'
    with (root / 'coordinator.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        queue = Queue(run / 'run.db')
        for name in FAULTS:
            manager.dispatch(run)
            draft, tests = challenge(name)
            repair_queue.advance(run, name, draft, tests, _script(root),
                                 reviewer='quality', trusted=trusted,
                                 after_submit=lambda: _pause(root, 'submitted') if name == 'b' else None)
        if queue.snapshot()['state'] == 'OPEN':
            require(queue.join('quality')['status'] == 'PASS', 'integration failed')
        repairs = reconcile(root)
        manager.export(run)
        delivery = _publish(root, run)
        _pause(root, 'published')
        report = dict(repairs=repairs, delivery=delivery, adapter_calls=3, submissions=3, joins=1)
        manager.dump(root / 'review.json', report)
        return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    parser.add_argument('--resume', action='store_true')
    parser.add_argument('--trusted-code', action='store_true', required=True)
    args = parser.parse_args()
    if not args.resume:
        start(args.root)
    print(json.dumps(resume(args.root, trusted=args.trusted_code), indent=2))
