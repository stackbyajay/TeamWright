"""Tiny offline adapter. Loading unittest and the full fixture is outside this mock's job."""
import os
from pathlib import Path
import time


def offline(packet, profile):
    """A small file rendezvous requires two different workers to overlap."""
    folder = Path(os.environ['AURA_TEST_POOL_DIR'])
    module = next(iter(packet['files']))
    start = time.monotonic_ns()
    with (folder / module).open('x') as out:
        print(os.getpid(), start, file=out)
    if profile['model'] == 'noisy':
        os.write(1, b'adapter-log-stdout\n')
        os.write(2, b'adapter-log-stderr\n')
    if module == 'build_log.py':
        if profile['model'] == 'await_sibling':
            while not (folder / 'submitted').exists():
                time.sleep(.01)
        if profile['model'] == 'late':
            try:
                time.sleep(3)
            except TimeoutError:
                (folder / 'deadline-caught').touch()
                time.sleep(.02)
        if profile['model'] == 'slow':
            time.sleep(3)
        if profile['model'] == 'crash':
            os._exit(3)
        if profile['model'] == 'reject':
            raise ValueError('simulated provider failure')
        if profile['model'] == 'invalid':
            return dict(ticket=packet['ticket'], files={module: 'if !??'})
    if profile['model'] == 'offline-test':
        while not all((folder / file).exists() for file in ('build_log.py','build_target.py')):
            time.sleep(.01)
    with (folder / module).open('a') as out:
        print(time.monotonic_ns(), file=out)
    return dict(ticket=packet['ticket'], files={module: 'raise AssertionError("never execute")\n'})
