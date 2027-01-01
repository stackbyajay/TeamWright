"""Only previously inspected controls and a local inert example run here."""
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / 'evidence/patch-study/qa/verify.py'
QA = ROOT / 'evidence/trace-study/qa'
LOCK = json.loads((QA / 'frozen.json').read_bytes())
EXAMPLE = b"def decode(chunks, carry=b''):\n    return [], b''\n"


class IndependentPatchVerification(unittest.TestCase):
    def setUp(self):
        self.scratch = Path(self.enterContext(TemporaryDirectory(dir=SCRIPT.parent)))
        self.candidate = self.scratch / 'candidate.py'
        self.candidate.write_bytes(EXAMPLE)
        self.report = self.scratch / 'qa.json'

    def invoke(self, task='framing', reviewed=None):
        cmd = [sys.executable, '-I', '-B', str(SCRIPT), '--task', task,
               '--candidate', str(self.candidate), '--reviewed-sha256',
               reviewed or sha256(self.candidate.read_bytes()).hexdigest(),
               '--out', str(self.report)]
        return subprocess.run(cmd, cwd=self.scratch, env={'TMPDIR': str(self.scratch)},
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=120)

    def test_both_controls_match_every_archived_outcome(self):
        for task, starter in [('pcm', 25), ('framing', 22), ('loadcurve', 19)]:
            for label, passed in [('starter', starter), ('reference', 30)]:
                with self.subTest(task=task, label=label):
                    old = json.loads((QA / f'{task}-{label}.json').read_bytes())
                    match, = [p for p, sha in LOCK[task]['files'].items()
                              if sha == old['source_sha256']]
                    self.candidate.write_bytes((ROOT / match).read_bytes())
                    result = self.invoke(task, old['source_sha256'])
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout + result.stderr, b'')
                    self.assertEqual(self.report.stat().st_mode & 0o777, 0o600)
                    report = json.loads(self.report.read_bytes())
                    self.report.unlink()
                    self.assertEqual(report['counts']['PASS'], passed)
                    self.assertEqual(sum(report['counts'].values()), 30)
                    self.assertEqual(report['adapter_sha256'], sha256(SCRIPT.read_bytes()).hexdigest())
                    self.assertEqual(report['controls'][label],
                                     dict(source_sha256=old['source_sha256'],
                                          cases_sha256=LOCK[task][label]))
                    for key in old.keys() - {'utc', 'python'}:
                        self.assertEqual(report[key], old[key], key)

    def test_measured_regression_is_neither_success_nor_incomplete(self):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stderr)
        report = json.loads(self.report.read_bytes())
        self.assertEqual(report['source_sha256'], sha256(EXAMPLE).hexdigest())
        self.assertTrue(report['valid'])
        self.assertTrue(any(report['regressions'].values()))
        self.assertGreater(report['counts']['FAIL'], 0)
        self.assertEqual(report['counts']['NOT_TESTED'], 0)

    def test_changed_bytes_and_existing_report_block_evaluation(self):
        self.candidate.write_bytes(EXAMPLE + b'\n')
        result = self.invoke(reviewed=sha256(EXAMPLE).hexdigest())
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'unexpected bytes', result.stderr)
        self.assertFalse(self.report.exists())
        self.report.write_bytes(b'earlier measurement')
        result = self.invoke()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b'output already exists', result.stderr)
        self.assertEqual(self.report.read_bytes(), b'earlier measurement')

    def test_malformed_or_nonlocal_proposals_stop_before_execution(self):
        for source in (b'def decode(', b'import sys\n' + EXAMPLE,
                       EXAMPLE.replace(b'decode', b'packetize'),
                       EXAMPLE.replace(b'return', b'global state\n    return'),
                       EXAMPLE.replace(b'[]', b'unknown()')):
            with self.subTest(source=source):
                self.candidate.write_bytes(source)
                result = self.invoke()
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse(self.report.exists())

    def test_verifier_and_lock_are_both_pinned_before_use(self):
        measure = runpy.run_path(str(SCRIPT))['measure']
        with patch.dict(measure.__globals__, QA=self.scratch):
            for name in ('independent.py', 'frozen.json'):
                with self.subTest(name=name):
                    for path in ('independent.py', 'frozen.json'):
                        (self.scratch / path).write_bytes((QA / path).read_bytes())
                    (self.scratch / name).write_bytes(b'changed')
                    with self.assertRaisesRegex(ValueError, 'unexpected bytes for ' + name):
                        measure('framing', self.candidate, sha256(EXAMPLE).hexdigest())
