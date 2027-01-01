import unittest
from aura.engineering import (
    ROOT, check_sources, inspect_proposal, integrate, load_project, packet, run_suite, verify
)


def checks(expected):
    return {'test_total.py': f'''import unittest
import total
class Case(unittest.TestCase):
    def test_value(self):
        self.assertEqual(total.double({expected}), {expected * 2})
'''}


def example():
    return dict(files={'total.py': 'def double(x): return x'}, brief='Double an integer',
                instructions='Change only total.py', public=checks(3), private=checks(7), needs=[])


def proposal(code='def double(x): return 2*x'):
    return dict(ticket='round1', files={'total.py': code})


class Engineering(unittest.TestCase):
    def setUp(self):
        self.job = example()

    def grade(self, p, reviewer='Bob'):
        return verify(self.job, 'round1', p, builder='Alice', reviewer=reviewer, timeout=2)

    def test_repair(self):
        result = self.grade(proposal())
        self.assertEqual(result['baseline']['status'], 'FAIL')
        self.assertEqual(result['private']['status'], 'PASS')
        self.assertEqual(result['candidate'], result['public']['source'])
        self.assertEqual(result['status'], 'PASS')

    def test_provider_packet(self):
        out = packet(self.job,'abc')
        self.assertEqual(set(out), {'ticket','brief','files','instructions','public_tests'})
        self.assertNotIn('double(7)', str(out))

    def test_identity(self):
        for name in ('Alice', ' aLiCe ', ' '):
            with self.assertRaises(ValueError):
                self.grade(proposal(), name)

    def test_public_only_solution(self):
        result = self.grade(proposal('def double(x): return 6'))
        self.assertEqual(result['public']['status'], 'PASS')
        self.assertEqual(result['private']['status'], 'FAIL')
        self.assertEqual(result['status'], 'FAIL')

    def test_stale_wrong_or_no_change(self):
        for bad in (dict(proposal(),ticket='yesterday'),dict(proposal(),files={'other.py':'pass'}),
                    proposal('def foo(:'),dict(proposal(),files=self.job['files']),{},
                    dict(proposal(), status='PASS')):
            with self.assertRaises(ValueError):
                inspect_proposal(self.job,'round1',bad)

    def test_scopes(self):
        for files in ({}, {'/tmp/a.py':'x'}, {'../foo.py':'x'}, {'app.py':''}, {'bad.txt':'hi'}):
            with self.assertRaises(ValueError):
                check_sources(files)

    def test_baseline_required(self):
        self.job['files'] = proposal()['files']
        self.assertEqual(self.grade(proposal('def double(x):return x+x'))['status'], 'BLOCKED')

    def test_empty_skipped_errors_timeout(self):
        for status,code in [
            ('NOT_TESTED','pass'),
            ('NOT_TESTED','import unittest\nclass T(unittest.TestCase):\n def test_s(self): self.skipTest("x")'),
            ('ERROR','raise RuntimeError("fixture")'),
            ('TIMEOUT','import time\ntime.sleep(5)')]:
            with self.subTest(code=code):
                actual = run_suite(self.job['files'], {'test_a.py': code}, timeout=0.6)
                self.assertEqual(actual['status'],status)

    def test_final_rerun(self):
        result = integrate({'a':self.job},{'a':proposal()['files']},checks(22))
        self.assertEqual(len(result['suites']),3)
        self.assertEqual(result['status'],'PASS')
        result = integrate({'a':self.job},{'a':proposal()['files']},{'test_stop.py':'pass'})
        self.assertEqual(result['status'],'NOT_TESTED')

    def test_pcm_baseline(self):
        pcm = load_project(ROOT/'examples/pcm')
        for job in pcm['jobs'].values():
            actual = run_suite(job['files'], job['public'])
            self.assertEqual(actual['status'],'FAIL',actual)

    def test_packet_is_copy(self):
        out = packet(self.job, 't')
        out['files'].clear()
        out['public_tests'].clear()
        self.assertEqual(self.job, example())

    def test_module_collision(self):
        for filename in ('os.py','test_total.py'):
            with self.assertRaises(ValueError):
                run_suite({filename:'pass'}, checks(1))

    def test_disappearing_assertion_blocked(self):
        self.job['public'] = {'test_drop.py': '''import unittest, total
class T(unittest.TestCase):
    def test_smoke(self): pass
    if total.double(1)==1:
        def test_value(self): self.assertEqual(total.double(3),6)
'''}
        result = self.grade(proposal())
        self.assertEqual(result['status'], 'BLOCKED')
        self.assertEqual(result['public']['ran'],1)
        self.assertEqual(result['baseline']['ran'],2)
        joined = integrate({'a':self.job},{'a':proposal()['files']},checks(2))
        self.assertEqual(joined['status'],'BLOCKED')

    def test_same_count_different_private_test_blocked(self):
        self.job['private'] = {'test_swap.py': '''import unittest, total
class T(unittest.TestCase):
    if total.double(1)==1:
        def test_one(self): pass
    else:
        def test_two(self): pass
'''}
        self.assertEqual(self.grade(proposal())['status'],'BLOCKED')

    def test_baseline_skip_cannot_be_hidden(self):
        self.job['private'] = {'test_conditional.py': '''import unittest, total
class T(unittest.TestCase):
    @unittest.skipIf(total.double(1)==1, "missing")
    def test_zero(self): self.assertEqual(total.double(0), 0)
'''}
        self.assertEqual(self.grade(proposal())['status'],'BLOCKED')
