from pathlib import Path
import shutil
import tempfile
import unittest

from aura.engineering import ROOT
from aura.native import interpret, qualify, snapshot, _run
import os
import sys

BASE = ROOT/'examples/pcm24_c'
FIX = ROOT/'evidence/pcm24_c/candidate/pcm24.c'


class Native(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.project = self.root/'project'
        shutil.copytree(BASE,self.project)

    def grade(self, candidate):
        return qualify(self.project,candidate,builder='c-worker', reviewer='qa')

    def test_protocol(self):
        for text,code in [(b'',0),(b'AURA 10 0\n',1),(b'AURA 10 2\n',0),
                          (b'AURA 11 0\n',0),(b'AURA 10 0\n',-1),
                          (b'AURA 10 11\n',1),(b'AURA 10 0\nMORE',0)]:
            with self.subTest(text=text,code=code):
                self.assertEqual(interpret(text,code,10)['status'],'ERROR')
        self.assertEqual(interpret(b'AURA 10 0\n',0,10)['status'],'PASS')
        self.assertEqual(interpret(b'AURA 10 2\n',1,10)['status'],'FAIL')

    def test_unchanged(self):
        with self.assertRaisesRegex(ValueError,'unchanged'):
            self.grade(BASE/'base/pcm24.c')

    def test_duplicate_field(self):
        config = self.project/'suite.json'
        config.write_text(config.read_text().replace('"module":','"module":"different.c","module":'))
        with self.assertRaisesRegex(ValueError,'duplicate'):
            snapshot(self.project,FIX)

    def test_hidden_extra_case(self):
        path = self.project/'private/nested'
        path.mkdir()
        (path/'extra.c').write_text('int main(void){return 1;}')
        with self.assertRaisesRegex(ValueError,'unlisted'):
            snapshot(self.project,FIX)

    def test_reviewer_exclusion(self):
        with self.assertRaisesRegex(ValueError,'independent'):
            qualify(BASE,FIX,builder='core',reviewer=' Core ')

    def test_timeout(self):
        code,_ = _run([sys.executable,'-c','import time; time.sleep(5)'],self.root,
                      {'PATH':os.defpath},0.15)
        self.assertIsNone(code)


@unittest.skipUnless(shutil.which('cc') and shutil.which('make'),'requires cc and make')
class Build(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.work = Path(td.name)
        self.proposal = self.work/'pcm24.c'

    def run_code(self,code):
        self.proposal.write_text(code)
        return qualify(BASE,self.proposal,builder='dev',reviewer='qa')

    def test_mutant_partial_tail(self):
        code = FIX.read_text().replace('available < 3','available < 3 || available % 3 != 0')
        self.assertNotEqual(code,FIX.read_text())
        report = self.run_code(code)
        self.assertEqual(report['status'],'FAIL')
        for v in report['profiles'].values():
            self.assertEqual(v['candidate'][0]['status'],'PASS')
            self.assertEqual(v['candidate'][1]['status'],'FAIL')

    def test_failed_compiler_cannot_reuse_existing_object(self):
        (self.work/'module.o').write_bytes(b'stale')
        report = self.run_code('#error invalid candidate\n')
        self.assertEqual(report['status'],'ERROR')
        for v in report['profiles'].values():
            for row in v['candidate']:
                self.assertEqual(row['stage'],'build')
                self.assertNotIn('module.o',row)
                self.assertNotIn('runtime_exit',row)

    def test_verified_fresh_objects(self):
        report = self.run_code(FIX.read_text())
        self.assertEqual(report['status'],'PASS')
        for profile in report['profiles'].values():
            self.assertEqual(len(profile['candidate']),3)
            for original, after in zip(profile['baseline'],profile['candidate']):
                self.assertEqual(original['test_source'],after['test_source'])
                self.assertNotEqual(original['module.o'],after['module.o'])
                self.assertEqual(after['status'],'PASS')
                self.assertEqual(after['failures'],0)
                self.assertEqual(after['source'],report['candidate'])
