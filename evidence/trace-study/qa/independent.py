"""Verify one previously inspected source on POSIX. This is not a sandbox.

Only QA records may contain private case IDs. Never pass reports to a worker.
Exit 0 means complete measurement, even if an assertion failed.
"""
import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
TASKS = {
    'pcm': ('packetizer', 'packets', 'pcm_packets.py',
            'evidence/packetizer/trial/blind/maple/pcm_packets.py',
            'evidence/packetizer/reference/pcm_packets.py'),
    'framing': ('framing', 'frames', 'frames.py', 'examples/framing/base/frames.py',
                'evidence/framing/reference/frames.py'),
    'loadcurve': ('loadcurve', 'loadcurve', 'loadcurve.py', 'examples/loadcurve/base/loadcurve.py',
                  'evidence/trace-study/reference/loadcurve.py'),
}

# Adapted from evidence/verified-repair/qa/independent.py. Each process
# receives exactly one test file and one source. Do not export tracebacks.
CHILD = r'''
import json, os, resource, sys, unittest
from pathlib import Path
for limit, value in ((resource.RLIMIT_CPU, 6), (resource.RLIMIT_FSIZE, 2 << 20),
                     (resource.RLIMIT_CORE, 0)):
    resource.setrlimit(limit, (value, value))
if sys.platform.startswith('linux'):
    resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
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
        self.passed.append(test.id())

    def addSubTest(self, test, subtest, err):
        raise RuntimeError('No subtests in frozen inventory')

suite = unittest.defaultTestLoader.loadTestsFromName(sys.argv[1])
result = suite.run(Outcomes())
if result.skipped or result.expectedFailures or result.unexpectedSuccesses:
    raise RuntimeError('Unexpected outcome')
records = [(name, 'PASS') for name in result.passed]
for pairs, state in [(result.failures, 'FAIL'), (result.errors, 'ERROR')]:
    records.extend((test.id(), state) for test, _ in pairs)
Path('result.json').write_text(json.dumps([result.started, result.finished, records]))
'''


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True, separators=(',', ':')).encode())


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def inputs(task):
    project, job, module, starter, reference = TASKS[task]
    base = 'examples/' + project + '/'
    suites = {job + '/' + kind: base + kind + '/test_' + module
              for kind in ('public', 'private')}
    suites['integrated'] = base + 'private/test_integrated.py'
    found = {str(p.relative_to(REPO)) for kind in ('public', 'private')
             for p in (REPO / base / kind).glob('test*.py')}
    require(found == set(suites.values()), 'changed suite inventory')
    files = {p: (REPO / p).read_bytes() for p in [starter, reference, *suites.values()]}
    return module, starter, reference, suites, files


def evaluate(module, source, filename, data):
    with TemporaryDirectory(prefix='qa-') as tmp:
        root = Path(tmp).resolve()
        (root / module).write_bytes(source)
        (root / filename).write_bytes(data)
        env = {'PATH': os.defpath, 'HOME': str(root), 'TMPDIR': str(root)}
        cmd = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', '-c', CHILD, Path(filename).stem]
        proc = subprocess.run(cmd, cwd=root, env=env, timeout=12, stdin=subprocess.DEVNULL,
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        require(proc.returncode == 0, 'incomplete suite')
        started, finished, records = json.loads((root / 'result.json').read_bytes())
    outcomes = dict(records)
    require(outcomes and len(outcomes) == len(records)
            and sorted(started) == sorted(finished) == sorted(outcomes)
            and set(outcomes.values()) <= {'PASS', 'FAIL', 'ERROR'}, 'invalid case inventory')
    return outcomes


def measure(task, source, reviewed_sha256):
    require(sha(source) == reviewed_sha256, 'source differs from inspected bytes')
    module, starter, reference, suites, files = inputs(task)
    frozen = (HERE / 'frozen.json').read_bytes()
    lock = json.loads(frozen)[task]
    require({p: sha(data) for p, data in files.items()} == lock['files'], 'fixture drift')
    report = dict(task=task, utc=datetime.now(timezone.utc).isoformat(), python=sys.version,
                  source_sha256=reviewed_sha256, source_digest=digest({module: source.decode()}),
                  verifier_sha256=sha(Path(__file__).read_bytes()), frozen_sha256=sha(frozen))

    def run(code):
        return {label: evaluate(module, code, Path(path).name, files[path])
                for label, path in suites.items()}

    positive = run(files[reference])
    baseline = run(files[starter])
    require(digest(positive) == lock['reference'] and digest(baseline) == lock['starter']
            and all(set(row.values()) == {'PASS'} for row in positive.values()), 'control drift')
    cases = run(source)
    regressions, restored = {}, {}
    for key, row in cases.items():
        before = baseline[key]
        require(row.keys() == before.keys() == positive[key].keys(), 'case inventory mismatch')
        kept = {case for case in row if row[case] == 'PASS'}
        original = {case for case in before if before[case] == 'PASS'}
        regressions[key] = sorted(original - kept)
        restored[key] = sorted(kept - original)
    totals = Counter(state for row in cases.values() for state in row.values())
    counts = {state: totals[state] for state in ('PASS', 'FAIL', 'ERROR', 'NOT_TESTED')}
    return dict(report, valid=True, counts=counts, cases=cases,
                regressions=regressions, restored=restored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task', choices=TASKS, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--reviewed-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True, help='new QA-only JSON file')
    args = parser.parse_args()
    try:
        require(not args.out.exists(), 'output already exists')
        require(args.candidate.is_file(), 'need one reviewed file')
        report = measure(args.task, args.candidate.read_bytes(), args.reviewed_sha256)
        with args.out.open('x', encoding='utf-8') as out:
            json.dump(report, out, sort_keys=True, indent=2)
            out.write('\n')
    except subprocess.TimeoutExpired:
        parser.error('suite timed out')
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print(args.task, report['counts'])


if __name__ == '__main__':
    main()
