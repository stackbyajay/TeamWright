"""Standalone acceptance checks shipped with a TeamWright command archive."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parent


class Command(unittest.TestCase):
    def test_examples(self):
        manifest = json.loads((ROOT / 'manifest.json').read_text(encoding='utf-8'))
        app = json.loads((ROOT / 'examples.json').read_text(encoding='utf-8'))
        entry = app['entrypoint']
        hashes = manifest['sha256']
        self.assertEqual(entry, manifest['entrypoint'])
        self.assertTrue({entry, 'examples.json', 'sample.in', 'expected.out', 'check_delivery.py'} <= hashes.keys())
        for name, expected in hashes.items():
            path = ROOT / name
            self.assertEqual(Path(name).name, name)
            self.assertFalse(path.is_symlink())
            self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), expected, name)
        self.assertEqual({c['output'] is None for c in app['cases']}, {True, False})
        self.assertEqual(2 * len(app['cases']), manifest['command_runs'])
        for case in app['cases']:
            for existing in (False, True):
                with self.subTest(case=case['name'], existing=existing), TemporaryDirectory() as tmp:
                    self.exercise(Path(tmp), entry, case, existing)

    def exercise(self, folder, entry, case, existing):
        source = folder / ('trace input.txt' if existing else 'sample.in')
        target = folder / ('updated report.txt' if existing else 'report.out')
        original = case['input'].encode()
        source.write_bytes(original)
        if existing:
            target.write_bytes(b'previous')
        proc = subprocess.run([sys.executable, '-BS', str(ROOT / entry), source.name, target.name],
                              cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, timeout=10)
        self.assertEqual(proc.stdout, b'')
        self.assertEqual(source.read_bytes(), original)
        expected = {source}
        if existing or case['output'] is not None:
            expected.add(target)
        self.assertEqual(set(folder.iterdir()), expected)
        if case['output'] is None:
            self.assertEqual(proc.returncode, 2)
            self.assertTrue(proc.stderr.strip())
            self.assertNotIn(b'Traceback', proc.stderr)
            if existing:
                self.assertEqual(target.read_bytes(), b'previous')
        else:
            self.assertEqual((proc.returncode, proc.stderr), (0, b''))
            self.assertEqual(target.read_bytes(), case['output'].encode())


if __name__ == '__main__':
    unittest.main()
