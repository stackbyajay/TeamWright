"""Replay individually reviewed PCM source against pinned test bytes on POSIX.

Run python3 -I -B independent.py --help for arguments. Run only with trusted
review records, test inputs and runtime. Resource limits are not a sandbox.
An invalid run exits nonzero. A complete run may include FAIL or ERROR cases.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

SOURCE = 'pcm_packets.py'
SUITES = {
    'packets/public': 'public/test_pcm_packets.py',
    'packets/private': 'private/test_pcm_packets.py',
    'integrated': 'private/test_integrated.py',
}
BASE = 'examples/packetizer/base/' + SOURCE
REFERENCE = 'evidence/packetizer/reference/' + SOURCE

# Start a fresh interpreter with only one suite and the reviewed source in cwd.
CHILD = r'''
import json, os, resource, sys, unittest
from pathlib import Path
for limit, value in ((resource.RLIMIT_AS, 256 << 20), (resource.RLIMIT_CPU, 6),
                     (resource.RLIMIT_FSIZE, 2 << 20), (resource.RLIMIT_CORE, 0)):
    resource.setrlimit(limit, (value, value))
sys.path.insert(0, os.getcwd())

class Outcomes(unittest.TestResult):
    def __init__(self):
        super().__init__()
        self.started, self.finished, self.passed = [], [], []

    def startTest(self, test):
        self.started.append(test.id())
        super().startTest(test)

    def stopTest(self, test):
        self.finished.append(test.id())
        super().stopTest(test)

    def addSuccess(self, test):
        self.passed.append(test)
        super().addSuccess(test)

    def addSubTest(self, test, subtest, err):
        raise RuntimeError('The frozen inventory contains no subtests')

suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
result = Outcomes()
suite.run(result)
if result.skipped or result.expectedFailures or result.unexpectedSuccesses:
    raise RuntimeError('Skip or expected failure in frozen suite')
records = [(t.id(), 'PASS', '') for t in result.passed]
for pairs, outcome in [(result.failures, 'FAIL'), (result.errors, 'ERROR')]:
    records.extend((t.id(), outcome, msg) for t, msg in pairs)
Path('result.json').write_text(json.dumps({
    'started': result.started, 'finished': result.finished, 'records': records,
}), encoding='utf-8')
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(files):
    return sha(json.dumps(files, sort_keys=True, separators=(',', ':')).encode())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_inventory(expected, actual, stage):
    needed, observed = Counter(expected), Counter(actual)
    require(needed == observed, f'{stage} inventory mismatch, missing '
            f'{sorted((needed-observed).elements())}, extra {sorted((observed-needed).elements())}')


def freeze_inputs(args):
    """Load the exact bytes to be run before starting any test process."""
    review_bytes = args.review.read_bytes()
    review = json.loads(review_bytes)
    require(review['decision'] == 'REVIEWED_FOR_EXECUTION', 'source has no execution review')
    lock_bytes = args.frozen.read_bytes()
    require(sha(lock_bytes) == review['frozen_sha256'], 'frozen inventory changed')
    lock = json.loads(lock_bytes)
    require(set(lock['suites']) == set(SUITES), 'missing or extra suites')
    inputs = {}
    for relative, expected in lock['pinned_sha256'].items():
        require(not Path(relative).is_absolute() and '..' not in Path(relative).parts,
                'invalid fixture path')
        inputs[relative] = (args.repo / relative).read_bytes()
        require(sha(inputs[relative]) == expected, f'changed fixture {relative}')
    require({BASE, REFERENCE} <= inputs.keys(), 'missing pinned control')
    suites = {}
    for label, relative in SUITES.items():
        data = inputs['examples/packetizer/' + relative]
        ids = lock['suites'][label]['ids']
        require(ids and ids == sorted(set(ids)), f'invalid pinned inventory for {label}')
        suites[label] = (data, ids)
    source = (args.code / SOURCE).read_bytes()
    require({SOURCE: sha(source)} == review['source_files'], 'code does not match review')
    report = dict(utc=datetime.now(timezone.utc).isoformat(), python=sys.version,
                  verifier_sha256=sha(Path(__file__).read_bytes()), scope='joined',
                  review_sha256=sha(review_bytes), frozen_sha256=sha(lock_bytes),
                  source_files=review['source_files'], source_digest=digest({SOURCE: source.decode()}),
                  suites={})
    return source, suites, report


def evaluate(source, label, data, ids, root):
    filename = Path(SUITES[label]).name
    row = dict(file=SUITES[label], raw_sha256=sha(data), suite_digest=digest({filename: data.decode()}),
               cases={}, details={}, ids=[], valid=False)
    with TemporaryDirectory(prefix='pcm-', dir=root) as tmp:
        work = Path(tmp).resolve()
        (work / SOURCE).write_bytes(source)
        (work / filename).write_bytes(data)
        env = {'PATH': os.defpath, 'HOME': str(work), 'TMPDIR': str(work)}
        command = [sys.executable, '-I', '-B', '-S', '-X', 'utf8', '-c', CHILD, Path(filename).stem]
        with (work/'out').open('wb') as stdout, (work/'err').open('wb') as stderr:
            with subprocess.Popen(command, cwd=work, env=env, stdin=subprocess.DEVNULL,
                                  stdout=stdout, stderr=stderr, start_new_session=True) as proc:
                try:
                    proc.wait(timeout=12)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                    row['issue'] = '12 second time limit exceeded'
        row.update(stdout=(work/'out').read_text(errors='replace'),
                   stderr=(work/'err').read_text(errors='replace'), exit_code=proc.returncode)
        try:
            require(proc.returncode == 0, f'runner exited {proc.returncode}')
            info = json.loads((work/'result.json').read_bytes())
            row['ids'] = sorted(info['started'])
            check_inventory(ids, row['ids'], 'started')
            check_inventory(ids, info['finished'], 'finished')
            check_inventory(ids, [r[0] for r in info['records']], 'reported')
            for case, outcome, detail in sorted(info['records']):
                require(outcome in ('PASS', 'FAIL', 'ERROR'), 'invalid outcome')
                row['cases'][case] = outcome
                if detail:
                    row['details'][case] = detail.replace(f'File "{work}/', 'File "')
            row['valid'] = True
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            row.setdefault('issue', str(exc))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True, help='root of the AURA checkout')
    parser.add_argument('--code', type=Path, required=True, help='folder containing pcm_packets.py')
    parser.add_argument('--out', type=Path, required=True, help='new JSON file in an existing directory')
    parser.add_argument('--review', type=Path, required=True, help='trusted review record for this source')
    parser.add_argument('--frozen', type=Path, default=Path(__file__).with_name('frozen.json'))
    args = parser.parse_args()
    require(not args.out.exists(), f'output already exists {args.out}')
    source, suites, report = freeze_inputs(args)
    for label, (data, ids) in suites.items():
        report['suites'][label] = evaluate(source, label, data, ids, args.out.parent)
    report['valid'] = all(row['valid'] for row in report['suites'].values())
    if report['valid']:
        report['counts'] = dict(Counter(outcome for row in report['suites'].values()
                                        for outcome in row['cases'].values()))
    with args.out.open('x', encoding='utf-8') as output:
        json.dump(report, output, sort_keys=True, indent=2)
        output.write('\n')
    if not report['valid']:
        for label, row in report['suites'].items():
            if not row['valid']:
                print(label, row['issue'], file=sys.stderr)
        return 2
    print(report['source_digest'], report['counts'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
