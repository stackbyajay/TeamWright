"""Small control cases for the offline host runner. Do not recurse into discovery."""
import contextlib
import io
import json
from pathlib import Path
import tarfile
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import validate_host as host


class HostValidation(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / 'results'
        self.pins = ('a' * 40, 'b' * 40)

    def test_checkout_pins_status_and_ignored_or_hidden_bytes(self):
        checkout = self.root / 'checkout'
        checkout.mkdir()
        module = checkout / 'module.py'
        module.write_bytes(b'x = 1')
        archive = io.BytesIO()
        with tarfile.open(fileobj=archive, mode='w') as stream:
            stream.add(module, 'module.py')
        pins = ('\n'.join([str(checkout), *self.pins]) + '\n').encode()

        def check(revision=pins, status=b''):
            replies = [revision, status, archive.getvalue()]
            with patch.object(host.subprocess, 'check_output', side_effect=replies):
                host.checkout(checkout, self.root / 'source', *self.pins, {})

        check()
        with self.assertRaisesRegex(ValueError, 'revision'):
            check(pins[:-2] + b'0\n')
        with self.assertRaisesRegex(ValueError, 'dirty'):
            check(status=b'!! ignored\n')
        module.write_bytes(b'x = 0')
        with self.assertRaisesRegex(ValueError, 'differs'):
            check()

    def test_missing_duplicate_or_out_of_scope_methods(self):
        parts = [dict(total=host.SHARDS, passed=[f'tests.module.C.test_{i}']) for i in range(host.SHARDS)]
        self.assertEqual(len(host.collect(parts)), host.SHARDS)
        for tail in [parts[0], dict(total=0, passed=[]), dict(total=host.SHARDS, passed=['other'])]:
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                host.collect(parts[:-1] + [tail])

    def test_skip_and_empty_cannot_pass(self):
        def skipped():
            raise unittest.SkipTest('unavailable')
        for tests in [[], [unittest.FunctionTestCase(skipped)]]:
            with patch.object(unittest.defaultTestLoader, 'discover', return_value=[unittest.TestSuite(tests)]), \
                    contextlib.redirect_stderr(io.StringIO()), self.assertRaises(ValueError):
                host.run_tests(self.out, 0)
            self.assertFalse(self.out.exists())

    def simulate(self, archive=b'sample', printed=None):
        def checkout(root, destination, *args):
            destination.mkdir()

        def execute(source, env, log, args, timeout):
            self.assertNotIn('TOKEN', env)
            if args[0] == '-c':
                Path(args[-2]).write_text(json.dumps(dict(total=host.SHARDS,
                                                        passed=['tests.demo.C.test_' + args[-1]])))
                return b''
            run = args[-1]
            run.mkdir()
            data = json.dumps(dict(status='PASS', archive_sha256=host.sha(b'sample'))).encode()
            (run / 'evidence.json').write_bytes(data)
            (run / 'periods.zip').write_bytes(archive)
            return data if printed is None else printed

        with patch.object(host, 'checkout', checkout), patch.object(host, 'execute', execute), \
                patch.object(host.os, 'getuid', return_value=1000), \
                patch.object(host.os, 'geteuid', return_value=1000), patch.dict(host.os.environ, TOKEN='secret'):
            return host.validate(*self.pins, self.out)

    def test_passing_report_binds_all_files_and_refuses_reuse(self):
        report = self.simulate()
        self.assertEqual(report, json.loads((self.out / 'report.json').read_text()))
        self.assertEqual(report['tests'], host.SHARDS)
        for field, filename in [('tests', 'tests.txt'), ('archive', 'periods.zip'), ('evidence', 'evidence.json')]:
            self.assertEqual(report[field + '_sha256'], host.sha((self.out / filename).read_bytes()))
        with self.assertRaises(FileExistsError):
            self.simulate()

    def test_damaged_delivery_blocks_report(self):
        with self.assertRaisesRegex(ValueError, 'qualification'):
            self.simulate(archive=b'damaged')
        self.assertFalse((self.out / 'report.json').exists())

    def test_stdout_must_agree_with_evidence(self):
        with self.assertRaisesRegex(ValueError, 'qualification'):
            self.simulate(printed=b'{"status":"PASS"}')
        self.assertFalse((self.out / 'report.json').exists())

    def test_refuse_root_or_in_tree_output_before_writes(self):
        with patch.object(host.os, 'getuid', return_value=0), self.assertRaisesRegex(ValueError, 'non-root'):
            host.validate(*self.pins, self.out)
        with patch.object(host, 'ROOT', self.root), patch.object(host.os, 'getuid', return_value=1000), \
                patch.object(host.os, 'geteuid', return_value=1000), self.assertRaisesRegex(ValueError, 'outside'):
            host.validate(*self.pins, self.out)
        self.assertFalse(self.out.exists())
