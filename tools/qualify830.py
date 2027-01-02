"""Compare clean and interrupted delivery on one trusted Linux host."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

from aura import adapter_runtime, manager
from aura.engineering import require
from aura.queue import Queue
from tools import check_period_delivery, repair_periods


def _checkpoint(root, point):
    db = root / 'run' / 'run.db'
    if point == 'worker':
        if not manager.matches(root / 'at-worker', b'["test_public.Parser.test_zero"]'):
            return None
        call, = adapter_runtime.records(db)
        require(call['task'] == 'a' and call['status'] == 'RUNNING', 'lost active worker')
        return call if call['heartbeat'] > call['started'] else None
    if not (root / ('at-' + point)).is_file():
        return None
    state = Queue(db).snapshot()
    if point == 'submitted':
        require(state['tasks']['b']['state'] == 'SUBMITTED'
                and state['tasks']['b']['checks'] == 0, 'missed submission boundary')
        return state['tasks']['b']['proposal']
    require(point == 'published' and state['state'] == 'READY_FOR_REVIEW'
            and not (root / 'review.json').exists(), 'missed publication boundary')
    return (root / 'periods.zip').read_bytes()


def _run(root, point=None):
    """Send signals only to the direct child owned by this supervisor."""
    command = [sys.executable, '-BS', '-m', 'tools.repair_periods',
               str(root), '--resume', '--trusted-code']
    with subprocess.Popen(command, cwd=repair_periods.ROOT, env={'PATH': os.defpath},
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE) as proc:
        try:
            if point is None:
                output, _ = proc.communicate(timeout=240)
                require(proc.returncode == 0, 'repair coordinator failed')
                return json.loads(output)
            end = time.monotonic() + 180
            while time.monotonic() < end and proc.poll() is None:
                saved = _checkpoint(root, point)
                if saved is not None:
                    proc.kill()
                    require(proc.wait(timeout=10) == -signal.SIGKILL, 'missing hard termination')
                    require(_checkpoint(root, point) is not None, 'checkpoint vanished')
                    return saved
                time.sleep(.025)
            raise ValueError('checkpoint not reached: ' + point)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=10)


def interrupted(root):
    repair_periods.start(root)
    points = ('worker', 'submitted', 'published')
    saved = {}
    for point in points:
        (root / ('hold-' + point)).touch(exist_ok=False)
    for point in points:
        try:
            saved[point] = _run(root, point)
        finally:
            (root / ('hold-' + point)).unlink()
    recovered = _run(root)
    db = root / 'run' / 'run.db'
    call = adapter_runtime.records(db)[0]
    require(all(call[k] == saved['worker'][k] for k in ('key', 'pid', 'started'))
            and call['status'] == 'DONE' and call['heartbeat'] > saved['worker']['heartbeat'],
            'original worker did not finish')
    state = Queue(db).snapshot()
    require(state['tasks']['b']['proposal'] == saved['submitted'], 'submission changed')
    require(manager.matches(root / 'periods.zip', saved['published']), 'archive changed on resume')
    return recovered, dict(signal='SIGKILL', checkpoints=list(points), same_worker=True,
                           same_submission=True, same_archive=True)


def qualify(root, *, trusted):
    require(trusted is True and sys.platform == 'linux', 'requires trusted code and Linux')
    root = root.resolve()
    root.mkdir(mode=0o700)
    with TemporaryDirectory(dir=root) as tmp:
        clean = Path(tmp) / 'control'
        repair_periods.start(clean)
        baseline = _run(clean)
        run = root / 'recovery'
        recovered, recovery = interrupted(run)
        require(recovered == baseline, 'interrupted diagnosis differs from the clean control')
        archive = root / 'periods.zip'
        payload = (clean / 'periods.zip').read_bytes()
        require(manager.matches(run / 'periods.zip', payload), 'different application after recovery')
        os.link(run / 'periods.zip', archive)
    recipient = check_period_delivery.verify(archive, trusted=trusted)
    sha = hashlib.sha256(payload).hexdigest()
    require(sha == recipient['archive_sha256'] == recovered['delivery']['archive_sha256'],
            'inconsistent delivery digest')
    report = dict(status='PASS', version='0.8.30', mode='seeded_operator_repair',
                  provider_calls=0, clean_control_identical=True, recovery=recovery,
                  archive_sha256=sha, recipient=recipient, **recovered)
    manager.dump(root / 'evidence.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='fresh private output directory')
    parser.add_argument('--trusted-code', action='store_true', required=True)
    args = parser.parse_args()
    print(json.dumps(qualify(args.root, trusted=args.trusted_code), indent=2))
