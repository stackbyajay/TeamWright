"""Exercise the offline repair commands with a synthetic magnitude project."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from aura.engineering import ROOT
from aura.repair_team_cli import _load


class RepairTeamCLI(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def cli(self, *args, status=0):
        run = subprocess.run([sys.executable, '-BS', '-m', 'aura', 'debug-project', *args],
                             cwd=ROOT, capture_output=True, text=True, timeout=60)
        self.assertEqual(run.returncode, status, run.stderr)
        if status == 2:
            self.assertNotIn('Traceback', run.stderr)
            return run.stderr
        return json.loads(run.stdout)

    def test_approved_archive_matches_verified_bytes(self):
        root = self.root
        public, private, proposal = (root / k for k in ('public', 'private', 'proposal'))
        for path in (public, private, proposal):
            path.mkdir()
        (public / 'core.py').write_text('def size(n): return n\n')
        (proposal / 'core.py').write_text('def size(n): return abs(n)\n')
        for folder in (public, proposal):
            (folder / 'pipeline.py').write_text('from core import size\ndef run(n): return size(n)\n')
        (public / 'README.md').write_text('Return the magnitude of an integer.')
        (public / 'cli.py').write_text('from pipeline import run\nprint(run(int(input())))\n')
        suite = ('import unittest, pipeline\nclass Size(unittest.TestCase):\n'
                 '    def test_zero(self): self.assertEqual(pipeline.run(0), 0)\n'
                 '    def test_negative(self): self.assertEqual(pipeline.run(-2), 2)\n')
        (public / 'test_public.py').write_text(suite)
        (private / 'test_hidden.py').write_text(suite.replace('2', '7'))
        (private / 'commands.json').write_text(json.dumps([dict(input=n, expected=abs(n))
                                                          for n in (-5, 4)]))
        inspection, diagnosis, packet = (root / k for k in ('inspect.json', 'why.json', 'packet.json'))
        diagnosis.write_text(json.dumps(dict(principle='Check both signs.',
            causes={'core.py': dict(line=1, reason='Returning n preserves its sign.')})))
        self.assertIn('--trusted-code', self.cli('inspect', root, status=2))
        args = ('inspect', root, '--trusted-code', '--output', inspection)
        observed = self.cli(*args)
        self.assertIn('already exists', self.cli(*args, status=2))
        handoff = self.cli('handoff', inspection, diagnosis, '--inspection-id', observed['inspection_id'],
                           '--analyst', 'A', '--engineer', 'B', '--reviewer', 'C',
                           '--topic', 'sign', '--output', packet)
        common = (root, packet, proposal, '--trusted-code', '--handoff-id')
        self.assertIn('pin', self.cli('verify', *common, 'stale', status=2))
        checked = self.cli('verify', *common, handoff['handoff_id'])
        self.assertEqual(checked['status'], 'READY_FOR_REVIEW')
        folder = root / 'approved'
        review = ('review', *common, handoff['handoff_id'], '--result-id', checked['result_id'],
                  '--reviewer', 'C', '--note', 'Both signs checked', '--export', folder, '--decision')
        self.cli(*review, 'REJECT', status=2)
        self.assertFalse(folder.exists())
        accepted = self.cli(*review, 'ACCEPT')
        self.assertEqual(_load(folder / 'lesson.json'), accepted['lesson'])
        self.assertEqual(_load(folder / 'review.json'), accepted['review'])
        self.assertEqual(sha256((folder / 'project.zip').read_bytes()).hexdigest(),
                         checked['archive_sha256'])

    def test_strict_input(self):
        path = self.root / 'record'
        for text in ('{"a":1,"a":2}', '{"n":NaN}', '{"n":1e999}', '[]', ' ' * 262144 + '{}'):
            path.write_text(text)
            with self.assertRaises(ValueError):
                _load(path)
