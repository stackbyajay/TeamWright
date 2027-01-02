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


class RetainedInventory(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.pins = ('a' * 40, 'b' * 40)
        self.names = ['tests.demo.C.test_a', 'tests.demo.C.test_b']

    def write(self, names=None, **changes):
        names = self.names if names is None else names
        data = ''.join(name + '\n' for name in names).encode()
        (self.folder / 'tests.txt').write_bytes(data)
        report = dict(status='PASS', system='Linux', uid_nonzero=True,
                      commit=self.pins[0], tree=self.pins[1], tests=len(names),
                      tests_sha256=host.sha(data))
        report.update(changes)
        raw = json.dumps(report).encode()
        (self.folder / 'report.json').write_bytes(raw)
        return host.sha(raw)

    def load(self, digest):
        return host.baseline_inventory(self.folder, digest, *self.pins)

    def test_earlier_invalid_test_count_class_is_rejected(self):
        # The 0.4.5 accounting review documented invalid test counts.
        # Reproduce the class on the release gate, not the historical helper.
        for count in [True, 0, 1, 3, 2.0, '2']:
            with self.subTest(count=count), self.assertRaisesRegex(ValueError, 'prior'):
                self.load(self.write(tests=count))
        self.assertEqual(self.load(self.write())[0]['tests'], 2)

    def test_incomplete_run_and_portable_subset_are_not_full_baselines(self):
        # The separate verification-order review in 0.4.5 documented a
        # partial public replay. Construct a partial inventory at this gate.
        ids = [f'tests.original.C.test_{i:04}' for i in range(8)]
        with self.assertRaisesRegex(ValueError, 'inventory'):
            self.load(self.write(ids[:5], tests=8))
        with self.assertRaisesRegex(ValueError, 'scope'):
            self.load(self.write(ids[:2], system='Darwin'))
        with self.assertRaisesRegex(ValueError, 'scope'):
            self.load(self.write(ids, status='FAIL'))
        self.assertEqual(self.load(self.write(ids))[0]['tests'], 8)

    def test_equal_or_higher_total_cannot_replace_old_method(self):
        prior = self.load(self.write())
        for replacement in [[self.names[0], 'tests.demo.C.test_c'],
                            [self.names[0], 'tests.demo.C.test_c', 'tests.demo.C.test_d']]:
            with self.assertRaisesRegex(ValueError, '1 prior'):
                host.retain_inventory(replacement, prior)
        self.assertEqual(host.retain_inventory(self.names, prior)['added'], 0)
        record = host.retain_inventory(self.names + ['tests.demo.C.test_c'], prior)
        self.assertEqual((record['retained'], record['added']), (2, 1))

    def test_report_and_test_inventory_pins_are_independent(self):
        digest = self.write()
        for field, value in [('commit', 'c' * 40), ('tree', 'd' * 40), ('uid_nonzero', 1)]:
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'scope'):
                self.load(self.write(**{field: value}))
        self.write()
        with self.assertRaisesRegex(ValueError, 'digest'):
            self.load('0' * 64)
        (self.folder / 'tests.txt').write_text('tests.demo.C.test_c\n' + self.names[1] + '\n')
        with self.assertRaisesRegex(ValueError, 'inventory'):
            self.load(digest)

    def test_malformed_passing_inventory(self):
        for names in [[], self.names[::-1], [self.names[0]] * 2, ['outside'],
                      ['tests.demo.C.test bad']]:
            with self.subTest(names=names), self.assertRaisesRegex(ValueError, 'inventory'):
                self.load(self.write(names))

    def test_host_stops_before_delivery_for_missing_prior_method(self):
        digest = self.write(['tests.demo.C.test_missing'])
        calls = []

        def checkout(root, destination, *args):
            destination.mkdir()

        def execute(source, env, log, args, timeout):
            calls.append(args[0])
            if args[0] != '-c':
                self.fail('delivery must not run after a lost regression')
            Path(args[-2]).write_text(json.dumps(dict(total=host.SHARDS,
                                                      passed=['tests.demo.C.test_' + args[-1]])))
            return b''

        output = self.folder / 'output'
        with patch.object(host, 'checkout', checkout), patch.object(host, 'execute', execute), \
                patch.object(host, 'parent_pins', return_value=self.pins), \
                patch.object(host.os, 'getuid', return_value=1000), \
                patch.object(host.os, 'geteuid', return_value=1000):
            with self.assertRaisesRegex(ValueError, '1 prior'):
                host.validate(*self.pins, output, prior_result=self.folder, prior_report_sha256=digest)
            self.assertEqual(calls, ['-c'] * host.SHARDS)
            self.assertFalse((output / 'report.json').exists())
