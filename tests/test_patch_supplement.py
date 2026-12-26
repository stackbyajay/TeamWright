"""Calibrate the supplemental checks on frozen controls, outside the study score."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from tools import patch_trial


class IndependentSupplement(unittest.TestCase):
    harness = patch_trial.QA/'stress.py'

    def test_differential_checks_distinguish_references_and_starters(self):
        launch = ("import runpy,sys; runpy.run_path(sys.argv[1])['worker']"
                  "(sys.argv[2],sys.stdin.buffer.read())")
        for task in patch_trial.study.TASKS:
            _,_,job,reference=patch_trial.study.assignment(task)
            for label,files in [('starter',job['files']), ('reference',reference)]:
                with self.subTest(task=task, control=label), TemporaryDirectory() as tmp:
                    source, = files.values()
                    proc=subprocess.run([sys.executable,'-I','-B','-c',launch,str(self.harness),task],
                                        input=source.encode(), capture_output=True, timeout=12,
                                        cwd=tmp,env={'LC_ALL':'C'})
                    if label=='starter':
                        self.assertNotEqual(proc.returncode,0)
                        self.assertIn(b'zero-based sample=',proc.stderr)
                    else:
                        self.assertEqual(proc.returncode,0,proc.stderr)
                        self.assertEqual(json.loads(proc.stdout),dict(valid=1200,invalid=300))

    def test_no_implicit_execution(self):
        with TemporaryDirectory() as tmp:
            proc=subprocess.run([sys.executable,'-I','-B',str(self.harness),str(Path(tmp))],
                                capture_output=True, timeout=10)
        self.assertEqual(proc.returncode,2)
        self.assertIn(b'--trusted-code',proc.stderr)
