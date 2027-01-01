"""Project inventory and isolated unittest results, without a provider."""
from pathlib import Path
import shutil
import tempfile
import unittest

from aura import project59 as p


FIXTURE = """import unittest
from sample import identity
class Cases(unittest.TestCase):
    def test_one(self):
        self.assertEqual(identity(1),1)
    def test_zero(self):
        self.assertEqual(identity(0),0)
"""
IDS = ['test_sample.Cases.test_one','test_sample.Cases.test_zero']


def check(src,tests=FIXTURE,ids=IDS):
    return p.run({'sample.py':src},{'sample.py':['identity','x']},
                 {'test_sample.py':tests},ids)


class Project(unittest.TestCase):
    def test_pinned_project_bytes(self):
        p._project_tree(Path(__file__).resolve().parents[1]/'examples/sensor')

    def test_extra_or_normalized_test_held(self):
        with tempfile.TemporaryDirectory() as root:
            sensor = Path(root)/'sensor'
            shutil.copytree(Path(__file__).resolve().parents[1]/'examples/sensor',sensor)
            extra = sensor/'private/test_other.py'
            extra.write_text(FIXTURE)
            with self.assertRaises(ValueError):
                p._project_tree(sensor)
            extra.unlink()
            f = sensor/'private/test_integrated.py'
            f.write_bytes(f.read_bytes().replace(b'\n',b'\r\n'))
            with self.assertRaises(ValueError):
                p._project_tree(sensor)

    def test_unpinned_archive(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(ValueError,'archived incident'):
                p.history(Path(root),Path(root))

    def test_fresh_process_observes_different_outcomes(self):
        self.assertEqual(check('def identity(x): return x')['cases'],dict.fromkeys(IDS,'PASS'))
        self.assertEqual(check('def identity(x): return 0')['cases'],
                         {IDS[0]:'FAIL',IDS[1]:'PASS'})
        self.assertEqual(check('def identity(x): raise ValueError')['cases'],
                         dict.fromkeys(IDS,'ERROR'))

    def test_signature_and_scope(self):
        for src in ['def wrong(x): return x','def identity(y): return y',
                    'def identity(x): return x\nother=1','def identity(x=1): return x']:
            with self.subTest(src=src):
                self.assertEqual(check(src)['status'],'UNSUPPORTED')

    def test_skip_is_never_pass(self):
        test = FIXTURE.replace('self.assertEqual(identity(0),0)',"self.skipTest('skip')")
        with self.assertRaisesRegex(ValueError,'did not complete'):
            check('def identity(x): return x',test)

    def test_wrong_inventory(self):
        for ids in (IDS[:1],IDS+IDS):
            with self.assertRaisesRegex(ValueError,'inventory'):
                check('def identity(x): return x',ids=ids)

    def test_net_change_cannot_hide_regression(self):
        original = {'private':dict(a='PASS',b='ERROR',c='FAIL')}
        final = {'private':dict(a='FAIL',b='PASS',c='PASS')}
        diff = p.transitions(original,final)
        self.assertEqual(diff['gains'],['private/b','private/c'])
        self.assertEqual(diff['losses'],['private/a'])
        self.assertEqual(diff['final_passes'],2)

    def test_no_credit_for_changing_error_to_failure(self):
        d = p.transitions({'public':{'x':'ERROR'}},{'public':{'x':'FAIL'}})
        self.assertEqual(d['gains'],[])
        self.assertEqual(d['unresolved'],['public/x'])

    def test_missing_or_renamed_suite(self):
        before = {'private':{'a':'PASS'}}
        for after in ({},{'private':{'b':'PASS'}},{'private':{'a':'SKIP'}}):
            with self.assertRaises(ValueError):
                p.transitions(before,after)
