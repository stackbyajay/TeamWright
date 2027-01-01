"""Synthetic continuity tests only. No operator state, credentials or remote I/O."""
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from tools import release_check813 as tool


class Continuity(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / 'private-test-name.json'
        self.values = {stage: str(i)*48 for i, stage in enumerate(tool.dispatch813.RELEASES)}
        self.pins = {k:sha256(v.encode()).hexdigest() for k,v in self.values.items()}
        self.enterContext(patch.object(tool.dispatch813, 'RELEASES', self.pins))
        self.path.write_text(json.dumps(self.values))
        self.path.chmod(0o600)

    def run_check(self, expected, diagnostic='', path=None):
        out = StringIO()
        with redirect_stdout(out), redirect_stderr(out):
            code = tool.main([str(path or self.path)])
        self.assertEqual(code, expected)
        text = out.getvalue()
        self.assertIn(diagnostic, text)
        for s in [*self.values.values(), *self.pins.values(), self.path.name, 'sensitive-test']:
            self.assertNotIn(s, text)
        return text

    def test_only_stages_printed_and_file_unchanged(self):
        before = self.path.read_bytes()
        for mode in (0o400, 0o600):
            self.path.chmod(mode)
            self.assertEqual(self.run_check(0), ''.join(k+' MATCH\n' for k in self.pins))
            self.assertEqual(before, self.path.read_bytes())
            self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_missing_path_never_creates(self):
        self.path.unlink()
        self.run_check(2,'missing')
        self.assertFalse(self.path.exists())

    def test_missing_swap_wrong_type_duplicate_or_wrong_value(self):
        for value,status in ((None,'MALFORMED'), (['sensitive-test'],'MALFORMED'),
                             ('a'*48,'MISMATCH'),(self.values['repair2'],'DUPLICATE')):
            self.path.write_text(json.dumps(dict(self.values, repair1=value)))
            self.run_check(1,'repair1 '+status)
        subset = self.values.copy()
        del subset['diagnose2']
        self.path.write_text(json.dumps(subset))
        self.run_check(1,'diagnose2 MISSING')
        swapped = dict(self.values,repair1=self.values['repair2'],repair2=self.values['repair1'])
        self.path.write_text(json.dumps(swapped))
        self.assertEqual(self.run_check(1).count('MISMATCH'),2)

    def test_bad_json_and_unexpected_fields(self):
        for raw in (b'{"sensitive-test":1,"sensitive-test":2}', b'{"sensitive-test":0}',
                    b'[]', b'{', b'\xff', b' '*4097):
            self.path.write_bytes(raw)
            self.run_check(2,'HOLD')

    def test_refuse_permissions(self):
        for mode in (0o640, 0o644, 0o660, 0o700):
            self.path.chmod(mode)
            self.run_check(2,'private')

    def test_refuse_links_and_nonregular_files(self):
        link = self.root / 'selflink'
        link.symlink_to(self.path)
        self.run_check(2,'symbolic link',link)
        parent = self.root / 'parentlink'
        parent.symlink_to(self.root)
        self.run_check(2,'symbolic link',parent/self.path.name)
        os.link(self.path,self.root/'alias')
        self.run_check(2,'without links')
        fifo = self.root / 'fifo'
        os.mkfifo(fifo,0o600)
        self.run_check(2,'regular file',fifo)
