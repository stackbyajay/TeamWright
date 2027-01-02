"""Verification from the recipient's side, including rehashed faulty deliveries."""
import hashlib
import io
import json
from pathlib import Path
import stat
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile, ZipInfo

from aura.application import _bundle
from aura.engineering import digest
from tools.check_period_delivery import verify
from tools.period_demo import PROJECT


class Recipient(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.archive = Path(tmp.name) / 'delivery.zip'
        self.app = json.loads((PROJECT / 'design.json').read_text())['application']
        self.source = {p.name: p.read_text() for p in (PROJECT / 'solution').glob('*.py')}

    def bundle(self):
        report = dict(status='READY_FOR_REVIEW', entrypoint=self.app['entrypoint'],
                      source=digest(self.source), contract=digest(self.app), audit='PASS',
                      command_runs=10)
        self.archive.write_bytes(_bundle(self.app, self.source, report))

    def rewrite(self, **changes):
        with ZipFile(self.archive) as original:
            files = {n: original.read(n) for n in original.namelist()}
        stream = io.BytesIO()
        with ZipFile(stream, 'w') as bundle:
            for name, data in (files | changes).items():
                entry = ZipInfo(name)
                if data is None:
                    entry.external_attr = stat.S_IFLNK << 16
                    data = b'expected.out'
                bundle.writestr(entry, data)
        self.archive.write_bytes(stream.getvalue())

    def test_standalone_interleaved_delivery(self):
        self.bundle()
        sha = hashlib.sha256(self.archive.read_bytes()).hexdigest()
        self.assertEqual(verify(self.archive, trusted=True),
                         dict(status='PASS', archive_sha256=sha, members=9,
                              bundled_command_runs=10, valid_runs=2, synthetic_records=4100,
                              streams=4, rejections=6))

    def test_trust_is_required_before_reading(self):
        with self.assertRaisesRegex(ValueError, 'explicit trust'):
            verify(self.archive, trusted=False)

    def test_bad_inventory_or_modified_code_never_executes(self):
        with patch('tools.check_period_delivery._run') as run:
            for changes in [{'../escape': b''}, {'period_report.py': None},
                            {'period_log.py': b' ' * 131073}, {'check_delivery.py': b'pass'}]:
                self.bundle()
                self.rewrite(**changes)
                with self.subTest(name=next(iter(changes))), self.assertRaises(ValueError):
                    verify(self.archive, trusted=True)
            run.assert_not_called()

    def test_empty_rehashed_checker_cannot_pass(self):
        self.bundle()
        with ZipFile(self.archive) as bundle:
            manifest = json.loads(bundle.read('manifest.json'))
        manifest['sha256']['check_delivery.py'] = hashlib.sha256(b'pass').hexdigest()
        self.rewrite(**{'check_delivery.py': b'pass', 'manifest.json': json.dumps(manifest)})
        with self.assertRaisesRegex(ValueError, 'bundled acceptance'):
            verify(self.archive, trusted=True)

    def test_dummy_passing_checker_does_not_prove_ten_commands_ran(self):
        self.bundle()
        dummy = (b'import unittest\nclass Fake(unittest.TestCase):\n'
                 b'    def test_pass(self): self.assertTrue(True)\nunittest.main()\n')
        with ZipFile(self.archive) as bundle:
            manifest = json.loads(bundle.read('manifest.json'))
        manifest['sha256']['check_delivery.py'] = hashlib.sha256(dummy).hexdigest()
        self.rewrite(**{'check_delivery.py': dummy, 'manifest.json': json.dumps(manifest)})
        with patch('tools.check_period_delivery._run') as run:
            with self.assertRaisesRegex(ValueError, 'bundled acceptance'):
                verify(self.archive, trusted=True)
            run.assert_not_called()

    def test_rehashed_counter_that_only_fails_on_longer_traces(self):
        self.source['period_stats.py'] += """
original = summarize
def summarize(events):
    rows = list(events)
    return original(rows[:1024])
"""
        self.bundle()
        with self.assertRaisesRegex(ValueError, 'wrong standalone report'):
            verify(self.archive, trusted=True)

    def test_rehashed_invalid_input_handler_that_damages_the_old_report(self):
        self.source['period_report.py'] = """import sys
from pathlib import Path
if Path(sys.argv[1]).read_bytes().endswith(b'\\xff'):
    Path(sys.argv[2]).write_bytes(b'')
    print('invalid encoding', file=sys.stderr)
    sys.exit(2)
""" + self.source['period_report.py']
        self.bundle()
        with self.assertRaisesRegex(ValueError, 'damaged an existing file'):
            verify(self.archive, trusted=True)
