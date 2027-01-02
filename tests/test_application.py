"""End-to-end delivery of reviewed fixtures, with no model transport."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from aura import application, design, dialogue, trial_sandbox
from aura.__main__ import main
from tools.period_demo import PROJECT, prepare_examples, replay


class Contract(unittest.TestCase):
    def setUp(self):
        self.spec = dialogue.read(PROJECT / 'design.json')
        self.app = self.spec['application']

    def test_entrypoint_must_own_the_goal(self):
        for name in ('period_log.py', '../period_report.py', 'absent.py'):
            with self.subTest(entry=name), self.assertRaisesRegex(ValueError, 'entrypoint'):
                design.preview(dict(self.spec, application=dict(self.app, entrypoint=name)))
        self.spec['contracts'][0]['module'] = 'check_delivery'
        with self.assertRaisesRegex(ValueError, 'reserved'):
            design.preview(self.spec)

    def test_input_inventory_and_contract_are_checked_before_start(self):
        ok, bad = self.app['cases'][0], self.app['cases'][-1]
        for cases in ([], [ok], [ok, ok], [ok, dict(bad, input=ok['input'])],
                      [ok, dict(bad, name=ok['name'])], [ok, dict(bad, output='')],
                      [ok, dict(bad, input='x' * 65537)], [ok, dict(bad, extra=1)],
                      [ok, dict(bad, output=True)], [bad, self.app['cases'][-2]]):
            with self.subTest(size=len(cases)), self.assertRaises(ValueError):
                design.preview(dict(self.spec, application=dict(self.app, cases=cases)))
        del self.spec['deliverables']
        with self.assertRaises(ValueError):
            design.preview(self.spec)

    def test_edited_examples_require_new_consent(self):
        with TemporaryDirectory() as tmp:
            project = prepare_examples(Path(tmp) / 'project')
            run = Path(tmp) / 'run'
            old = dialogue.begin(run, project)
            self.app['cases'][0]['output'] = 'new'
            (project / 'design.json').write_text(json.dumps(self.spec))
            new = dialogue.respond(run, 'yes', fixture=True)
            self.assertIn('notice', new)
            self.assertNotEqual(new['scope_id'], old['scope_id'])
            self.assertFalse((run / 'run.db').exists())


class CommandChecks(unittest.TestCase):
    def setUp(self):
        self.app = dict(entrypoint='app.py', cases=[
            dict(name='copy', input='valid', output='VALID'),
            dict(name='reject', input='bad', output=None)])
        self.code = """import sys
from pathlib import Path
src, dst = map(Path, sys.argv[1:])
if src.read_text() == 'bad':
    print('invalid', file=sys.stderr)
    sys.exit(2)
dst.write_text(src.read_text().upper())
"""

    def test_reject_fixed_paths_mutation_litter_and_damaged_prior_output(self):
        for fault in [
            self.code.replace("sys.argv[1:]", "['sample.in', 'report.out']"),
            self.code + "src.write_text('changed')",
            self.code + "Path('junk').touch()",
            self.code.replace('sys.exit(2)', "dst.unlink(missing_ok=True)\n    sys.exit(2)"),
            self.code.replace('dst.write_text', 'dst.symlink_to(src) #'),
        ]:
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                application.exercise(self.app, {'app.py': fault}, {})

    def test_reject_uncertain_or_wrong_command_results(self):
        for result in [(124, '', ''), (125, '', ''), (1, '', ''), (0, 'noise', ''), (2, '', '')]:
            with self.subTest(result=result), patch.object(trial_sandbox, 'run', return_value=result), \
                    self.assertRaises(ValueError):
                application.exercise(self.app, {'app.py': self.code}, {})

    def test_ignored_helper_and_crashing_control_earn_no_credit(self):
        source = {'app.py': self.code, 'work.py': 'def upper(s): return s.upper()'}
        jobs = {'a': dict(files={'work.py': 'def upper(s): return s'})}
        with self.assertRaisesRegex(ValueError, 'No output change for work.py'):
            application.exercise(self.app, source, jobs)
        source['app.py'] = 'from work import upper\n' + self.code.replace(
            'src.read_text().upper()', 'upper(src.read_text())')
        jobs['a']['files']['work.py'] = 'raise RuntimeError()'
        with self.assertRaisesRegex(ValueError, 'invalid control'):
            application.exercise(self.app, source, jobs)


class Delivery(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.run_dir = cls.root / 'new parent' / 'run'
        cls.project = replay(cls.run_dir)

    def test_no_implicit_execution_or_overwrite(self):
        target = self.root / 'old.zip'
        with patch('aura.audit.audit') as audit:
            with self.assertRaises(ValueError):
                application.package(self.project, self.run_dir, target)
            target.write_bytes(b'old')
            with self.assertRaises(ValueError):
                application.package(self.project, self.run_dir, target, trusted=True)
            self.assertEqual(target.read_bytes(), b'old')
            audit.assert_not_called()

    def test_detect_changed_source_assignment_or_export_before_execution(self):
        archive = self.root / 'blocked.zip'
        for name in ('outbox/a-1.json', 'candidate/period_log.py', 'evidence.json'):
            path = self.run_dir / name
            original = path.read_bytes()
            try:
                path.write_bytes(b'{}')
                with self.subTest(name=name), patch('aura.audit.audit') as audit, self.assertRaises(ValueError):
                    application.package(self.project, self.run_dir, archive, trusted=True)
                audit.assert_not_called()
                self.assertFalse(archive.exists())
            finally:
                path.write_bytes(original)

    def test_package_and_run_from_fresh_directory(self):
        from contextlib import redirect_stdout
        archive = self.root / 'review.zip'
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['deliver', str(self.run_dir), str(self.project),
                                   str(archive), '--trusted-code']), 0)
        report = json.loads(out.getvalue())
        self.assertEqual(report['archive_sha256'], hashlib.sha256(archive.read_bytes()).hexdigest())
        self.assertEqual(report['status'], 'READY_FOR_REVIEW')
        self.assertEqual(report['agreement_source'], 'demo_replay')
        self.assertEqual(report['command_runs'], 10)
        self.assertEqual(report['test_methods'], 8)
        self.assertEqual(set(report['witnesses']), {'a', 'b'})
        folder = self.root / 'standalone app'
        with ZipFile(archive) as bundle:
            self.assertEqual(set(bundle.namelist()), {
                'period_log.py', 'period_stats.py', 'period_report.py', 'README.md', 'examples.json',
                'sample.in', 'expected.out', 'manifest.json', 'check_delivery.py'})
            bundle.extractall(folder)
        manifest = dialogue.read(folder / 'manifest.json')
        for name, pin in manifest['sha256'].items():
            self.assertEqual(hashlib.sha256((folder / name).read_bytes()).hexdigest(), pin)
        for name in ('period_log.py', 'period_stats.py', 'period_report.py'):
            self.assertEqual((folder / name).read_bytes(), (self.run_dir / 'candidate' / name).read_bytes())

        def run(*args):
            return subprocess.run([sys.executable, '-BS', *args], cwd=folder, env={},
                                  capture_output=True, timeout=20)
        self.assertEqual(run('period_report.py', 'sample.in', 'report.out').returncode, 0)
        self.assertEqual((folder / 'report.out').read_bytes(), (folder / 'expected.out').read_bytes())
        check = run('check_delivery.py')
        self.assertEqual(check.returncode, 0, check.stderr)
        (folder / 'examples.json').write_text('{"cases":[],"entrypoint":"period_report.py"}')
        self.assertNotEqual(run('check_delivery.py').returncode, 0)
