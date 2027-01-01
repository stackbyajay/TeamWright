"""Check the public parallel CLI with two real local processes and inspected fixtures.

Run from a trusted checkout with Python 3.11+. Approval is simulated. The adapter
returns fixed sources. The deliberate barrier proves overlap, not speedup.
"""
from collections import Counter
from hashlib import sha256
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / 'tests/fixtures/summary'
FILES = {'a': 'build_log.py', 'b': 'build_target.py', 'c': 'build_report.py'}
FIXTURE = '1090a22818b3b38fb5a6fe83d26b8334804f676c1e2967c7ddec4a4893eaeb97'


def require(ok, detail):
    if not ok:
        raise RuntimeError(detail)


def read(path):
    return json.loads(path.read_bytes())


def expected(task):
    name = FILES[task]
    return {name: (PROJECT / 'reference' / name).read_text(encoding='utf-8')}


def answer(packet, profile):
    """Trusted custom adapter. Record every entry, including any duplicate."""
    folder = Path(os.environ['PARALLEL_TRACE'])
    task, = (k for k, name in FILES.items() if list(packet['files']) == [name])
    tag = f'{task}-{os.getpid()}'
    (folder / f'start-{tag}-{time.monotonic_ns()}').touch(exist_ok=False)
    require(set(packet) == {'brief', 'files', 'instructions', 'public_tests', 'ticket'},
            'unexpected private or missing data in worker packet')
    if task in 'ab':
        # Only the observing process can release the two calls.
        deadline = time.monotonic() + 16
        while not (folder / 'release').exists():
            require(time.monotonic() < deadline, 'worker barrier timed out')
            time.sleep(.01)
    proposal = dict(ticket=packet['ticket'], files=expected(task))
    (folder / f'end-{tag}-{time.monotonic_ns()}').touch(exist_ok=False)
    return proposal


def times(folder, kind):
    stamps = {}
    for marker in folder.glob(kind + '-*'):
        _, task, pid, stamp = marker.name.split('-')
        require(task not in stamps, f'duplicate {kind} for {task}')
        stamps[task] = (int(pid), int(stamp))
    return stamps


def exercise(folder, *, cancel=False, restart=False):
    folder.mkdir()
    run = folder / 'run'
    config = folder / 'profiles.toml'
    config.write_text('[profiles.lab]\nkind="custom"\nmodel="offline-summary"\n'
                      'adapter="check_parallel:answer"\ntimeout=20\nmax_tokens=1024\n')
    env = dict(PATH=os.defpath, PYTHONPATH=str(ROOT / 'tools'), PARALLEL_TRACE=str(folder),
               PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1')
    options = dict(cwd=ROOT, env=env, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    command = [sys.executable, '-B', '-m', 'aura']
    profile = ['--profile', 'lab', '--config', config]

    def cli(op, *args, reject=False):
        process = subprocess.run([*command, op, run, *args], timeout=45, **options)
        require(process.returncode in ((1, 2) if reject else (0,)),
                f'{op} exited {process.returncode}: {process.stderr[:250]}')
        if not reject:
            return json.loads(process.stdout)

    def verify(task):
        path = run / 'proposals' / f'{task}-1.json'
        require(read(path)['files'] == expected(task), f'unknown source for {task}')
        token = cli('submit', task, path, '--worker', 'provider-' + task)['review_handle']
        inspection = cli('inspect', task)
        require(inspection['handle'] == token and inspection['files'] == expected(task),
                f'review mismatch on {task}')
        check = cli('verify', task, token, '--reviewer', 'quality', '--trusted-code')
        require(check['status'] == 'PASS', f'{task} failed verification')

    cli('new', PROJECT)
    cli('parallel', *profile, reject=True)
    require(not (run / 'run.db').exists() and not (run / 'outbox').exists()
            and not times(folder, 'start'), 'preapproval work')
    # Only the fixture API can label this consent explicitly as a replay.
    from aura import dialogue
    dialogue.respond(run, 'yes', fixture=True)
    ticket = read(run / 'outbox/a-1.json')['ticket']
    with subprocess.Popen([*command, 'parallel', run, *profile], cwd=ROOT, env=env,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as batch:
        try:
            deadline = time.monotonic() + 12
            while len(times(folder, 'start')) < 2:
                if batch.poll() is not None:
                    raise RuntimeError('early stop at worker barrier: ' + batch.communicate()[1][:250])
                require(time.monotonic() < deadline, 'two workers never reached the barrier')
                time.sleep(.01)
            starts = times(folder, 'start')
            require(set(starts) == {'a', 'b'} and starts['a'][0] != starts['b'][0],
                    'incorrect concurrency or assignment')
            status = cli('status')
            require(status['slots']['occupied'] == 2 and status['slots']['cap'] == 2
                    and all(status['tasks'][k]['stage'] == 'PROVIDER_RESERVED' for k in 'ab')
                    and status['tasks']['c']['attempt'] == 0, 'capacity or dependency violation')
            if cancel:
                require(cli('cancel')['state'] == 'CANCELLED', 'cancellation refused')
            else:
                if restart:
                    # Kill only this test's coordinator. Its two local workers are
                    # already waiting inside the controlled adapter.
                    batch.kill()
                    require(batch.wait(timeout=5) == -signal.SIGKILL, 'coordinator was not interrupted')
                rival = cli('parallel', *profile)
                require(not rival['outcomes'] and times(folder, 'start') == starts,
                        'a competing coordinator attempted a duplicate call')
            (folder / 'release').touch()
            out, err = batch.communicate(timeout=25)
            expected_exit = -signal.SIGKILL if restart else (1 if cancel else 0)
            require(batch.returncode == expected_exit,
                    f'parallel exited {batch.returncode}: {err[:250]}')
        finally:
            (folder / 'release').touch()
            if batch.poll() is None:
                batch.kill()

    if cancel:
        cli('parallel', *profile, reject=True)
        stale = folder / 'late.json'
        stale.write_text(json.dumps(dict(ticket=ticket, files=expected('a'))))
        cli('submit', 'a', stale, '--worker', 'provider-a', reject=True)
        cli('export', reject=True)
        stopped = cli('status')
        require(stopped['state'] == 'CANCELLED' and not stopped['inspections'] and
                not (run / 'candidate').exists() and times(folder, 'start') == starts and
                all(t['state'] == 'CANCELLED' for t in stopped['tasks'].values()),
                'a stale result advanced the cancelled run')
        return dict(state='CANCELLED', calls=len(starts), stale='REJECTED', export='REFUSED')

    if restart:
        deadline = time.monotonic() + 12
        while not all((run / 'receipts' / f'{k}-1.json').is_file() for k in 'ab'):
            require(time.monotonic() < deadline, 'worker receipts missing after coordinator restart')
            time.sleep(.02)
        resumed = cli('parallel', *profile)
        require(resumed['inspections'] == ['a', 'b'] and not resumed['outcomes']
                and not resumed['issues'] and resumed['tasks']['c']['attempt'] == 0
                and times(folder, 'start') == starts, 'restart lost work or repeated an adapter call')
        for task in 'ab':
            require(read(run/'proposals'/f'{task}-1.json')['files'] == expected(task),
                    'recovered source mismatch')

    ends = times(folder, 'end')
    require(set(ends) == set(starts) and all(ends[k][0] == starts[k][0] for k in starts),
            'worker identity mismatch')
    origin = min(t for _, t in starts.values())
    overlap = min(t for _, t in ends.values()) - max(t for _, t in starts.values())
    require(overlap > 0, 'no observed overlap')
    result = resumed if restart else json.loads(out)
    require(result['executed'] is False and result['next_owner'] == 'human'
            and set(result['inspections']) == {'a', 'b'} and not result['issues']
            and all(result['tasks'][k]['state'] == 'BUILDING' for k in 'ab')
            and result['tasks']['c']['stage'] == 'DEPENDENCY',
            'inspection barrier, source handoff or dependency violated')
    # Re-enter through new CLI processes before and after checking only A.
    for pending in (['a', 'b'], ['b']):
        repeat = cli('parallel', *profile)
        require(times(folder, 'start') == starts and sorted(repeat['inspections']) == pending and
                repeat['tasks']['c']['attempt'] == 0 and not (run / 'outbox/c-1.json').exists(),
                'duplicate call or premature dependency release')
        verify(pending[0])
    require(cli('parallel', *profile)['inspections'] == ['c'], 'dependent proposal missing')
    verify('c')
    require(cli('join', '--reviewer', 'quality', '--trusted-code')['status'] == 'PASS',
            'integration failed')
    cli('join', '--reviewer', 'quality', '--trusted-code', reject=True)
    require(cli('export')['state'] == 'READY_FOR_REVIEW', 'unexpected final state')
    saved = read(run / 'evidence.json')
    events = saved['events']
    actions = [(e['action'], e.get('task')) for e in events]
    for op in ('CLAIM', 'PICKUP', 'SUBMIT', 'CHECK', 'CHECKED'):
        require(Counter(t for action, t in actions if action == op) == Counter('abc'),
                f'duplicate or missing {op}')
    require(all(actions.index(('CHECKED', k)) < actions.index(('CLAIM', 'c')) for k in 'ab')
            and saved['joins'] == 1 and set(times(folder, 'start')) == set(FILES),
            'dependency order, joins or invocation count changed')
    audit = cli('audit', PROJECT, '--rerun-trusted-code')
    require(all(audit[k] == 'PASS' for k in ('consistency', 'baseline_replay', 'rerun')) and
            audit['agreement_source'] == 'demo_replay' and audit['test_methods'] == 13,
            'independent replay disagrees with saved records')
    workers = {k: dict(pid=pid, start_ns=start-origin, end_ns=ends[k][1]-origin)
               for k, (pid, start) in sorted(starts.items())}
    if restart:
        return dict(interruption='SIGKILL', calls_at_recovery=len(starts), recovered=resumed['inspections'],
                    duplicates=0, dependent_attempts_at_recovery=resumed['tasks']['c']['attempt'],
                    state=saved['state'], calls=len(times(folder, 'start')), joins=saved['joins'],
                    replay=audit['rerun'], tests=audit['test_methods'])
    return dict(state=saved['state'], workers=workers, overlap_ns=overlap, calls=len(times(folder, 'start')),
                joins=saved['joins'], replay=audit['rerun'], tests=audit['test_methods'],
                events=['/'.join(filter(None, pair)) for pair in actions])


def main():
    files = sorted(p for p in PROJECT.rglob('*') if p.is_file() and '__pycache__' not in p.parts)
    digest = sha256(b''.join(str(p.relative_to(PROJECT)).encode() + b'\0' +
                             p.read_bytes() + b'\0' for p in files)).hexdigest()
    require(digest == FIXTURE, 'reviewed fixture changed')
    sys.path.insert(0, str(ROOT))
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        success = exercise(root / 'success')
        cancellation = exercise(root / 'cancellation', cancel=True)
        restart = exercise(root / 'restart', restart=True)
    print(json.dumps(dict(mode='offline_fixture', live_model='NOT_TESTED',
                          success=success, cancellation=cancellation, restart=restart, result='PASS')))


if __name__ == '__main__':
    main()
