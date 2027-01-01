"""Only reviewed toy code executes here. No provider or retained submission is needed."""
import copy
from pathlib import Path
import unittest

from aura import compact, feedback
from aura.engineering import digest, load_project, run_suite


PUBLIC = """import unittest
from example import f

class Main(unittest.TestCase):
    def test_pair(self):
        self.assertEqual(f('a, b != c'), 'ไทย')
    def test_even(self):
        for value in [2, 4]:
            with self.subTest(value=value):
                self.assertEqual(f(value), value + 1)
    def test_missing(self):
        self.assertRaises(ValueError, f, -1)
    def test_broken(self):
        self.assertEqual(f(None), 1)

class Another(unittest.TestCase):
    def test_missing(self):
        self.assertEqual(f(3), 5)
"""
DRAFT = {'example.py': """def f(x):
    print('DO_NOT_FORWARD')
    if x is None:
        raise TypeError('no value')
    return x
"""}


class Compact(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.job = dict(public={'test_example.py': PUBLIC}, private={'secret.py': 'PRIVATE'},
                       files={'example.py': 'def f(x): return None\n'}, instructions='PRIVATE')
        raw = run_suite(DRAFT, cls.job['public'], public_details=True)
        cls.evidence = feedback.checked(raw, DRAFT, cls.job['public'], raw, public=True)

    def render(self, limit=4096):
        return compact.render(self.job, DRAFT, self.evidence, limit)

    def test_coverage_measurements_and_utf8(self):
        out = self.render()
        self.assertEqual(len(out.splitlines()), 5)
        self.assertIn("f('a, b != c')", out)
        self.assertIn("'ไทย'", out)
        self.assertIn('f(None) TypeError no value', out)
        self.assertIn('test_example.Main.test_missing f(-1) no ValueError', out)
        self.assertIn('test_example.Another.test_missing f(3) 3!=5', out)
        self.assertNotIn('self.assert', out)
        self.assertFalse(out.endswith('\n'))
        self.assertEqual(out, self.render(len(out.encode())))
        self.assertNotEqual(out, self.render(len(out.encode()) - 1))

    def test_subtests_identified_without_repeating_a_method(self):
        line, = [s for s in self.render().splitlines() if 'test_even' in s]
        self.assertIn('(value=2) 2!=3', line)
        self.assertIn('(value=4) 4!=5', line)
        self.assertNotIn('for value in', line)
        limited = self.render(161)
        self.assertIn('test_even [1/2 shown]', limited)

    def test_never_spend_another_methods_coverage(self):
        omitted = 0
        for limit in (1, 30, 100, 140, 160, 200, 256, 320, 512):
            with self.subTest(limit=limit):
                try:
                    out = self.render(limit)
                except ValueError:
                    self.assertLess(limit, 160)
                    omitted += 1
                    continue
                self.assertLessEqual(len(out.encode()), limit)
                self.assertEqual(len(out.splitlines()), 5)
                for method in ['test_even','test_pair','test_broken','Main.test_missing',
                               'Another.test_missing']:
                    self.assertEqual(out.count(method), 1)
        self.assertGreater(omitted, 0)

    def test_reject_bad_budget(self):
        for bad in [True, None, 256.0, '200', 0, -1]:
            with self.subTest(limit=bad), self.assertRaises(ValueError):
                self.render(bad)

    def test_reject_contradictory_public_evidence(self):
        for key, bad in [('source','stale'),('suite','different'),('ran',True),
                         ('observations',[]),('status','PASS'),('failed_ids',[])]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                compact.render(self.job, DRAFT, dict(self.evidence, **{key:bad}), 500)

    def test_line_separators_escaped_in_observations_and_subtests(self):
        for sep in ['\n', '\r', '\u2028', '\x85']:
            evidence = copy.deepcopy(self.evidence)
            note = evidence['observations'][0]
            note['detail'] = 'first' + sep + 'second'
            note = next(n for n in evidence['observations'] if 'value=2' in n['test'])
            label = note['test']
            note['test'] = label + 'one' + sep + 'two'
            for field in ('subtests','failed_ids'):
                evidence[field][evidence[field].index(label)] = note['test']
            with self.subTest(separator=sep):
                out = compact.render(self.job, DRAFT, evidence, 500)
                self.assertEqual(len(out.splitlines()), 5)
                self.assertIn('first' + repr(sep)[1:-1] + 'second', out)
                self.assertIn('one' + repr(sep)[1:-1] + 'two', out)

    def test_blank_exception_detail_preserves_kind(self):
        evidence = copy.deepcopy(self.evidence)
        note = next(n for n in evidence['observations'] if n['test'].endswith('test_pair'))
        note['detail'] = '  '
        out = compact.render(self.job, DRAFT, evidence, 500)
        self.assertIn("test_pair f('a, b != c') AssertionError", out)

    def test_passing_method_with_same_name_requires_qualification(self):
        evidence = copy.deepcopy(self.evidence)
        passed = 'test_example.Another.test_missing'
        evidence['failed_ids'].remove(passed)
        evidence['failures'] -= 1
        evidence['observations'] = [n for n in evidence['observations'] if n['test'] != passed]
        out = compact.render(self.job, DRAFT, evidence, 500)
        self.assertIn('test_example.Main.test_missing ', out)
        self.assertNotIn(passed, out)

    def test_projection_only_uses_public_assertions(self):
        extras = dict(log='PRIVATE', stdout='PRIVATE', rationale='PRIVATE', review='PRIVATE')
        evidence = dict(self.evidence, **extras)
        snapshot = copy.deepcopy(evidence)
        out = compact.render(dict(self.job, **extras), DRAFT, evidence, 500)
        self.assertEqual(out, self.render())
        self.assertEqual(snapshot, evidence)
        for value in ['PRIVATE','DO_NOT_FORWARD','Traceback']:
            self.assertNotIn(value, out)

    def test_pulse_regression_keeps_the_last_mismatch(self):
        # Synthetic failure records on the public contract. No candidate is executed.
        job = load_project(Path(__file__).parent/'fixtures/pulse45')['jobs']['a']
        keys = sorted(feedback._examples(job['public']))
        details = ['ValueError not raised by windows',
                   'Lists differ: [(1, 4, 3), (4, 6, 2)] != [(4, 6, 0), (4, 6, 2)]',
                   'ValueError not raised by windows',
                   'Lists differ: [(2, 4, 1), (4, 6, 0), (6, 250, 1)] != [(250, 262, 1), (260, 265, 0)]']
        prior = {'pulses.py': 'def windows(events,stop): return []\n'}
        notes = [dict(test=key, kind='AssertionError', detail=detail)
                 for key, detail in zip(keys, details, strict=True)]
        sample = dict(ran=4, status='FAIL', failures=4, errors=0, ids=keys, subtests=[],
                      failed_ids=keys, error_ids=[], observations=notes,
                      source=digest(prior), suite=digest(job['public']))
        out = compact.render(job, prior, sample, 340)
        self.assertLessEqual(len(out.encode()), 340)
        for key in keys:
            self.assertEqual(out.count(key.split('.')[-1]), 1)
        self.assertEqual(out.count('windows('), 4)
        self.assertIn('(6,250,1)]!=[(250,262,1)', out)

        # Only the size of the metered draft changes. At the boundary every
        # failure must still fit alongside the minimum useful edit allowance.
        from aura import targeted, paired_model, paired_budget
        row = dict(role='draft', max_output=352, timeout_seconds=280,
                   input_tokens=344, output_tokens=263, elapsed_seconds=188.85)
        def request(inputs):
            return targeted.request(job, [dict(row, input_tokens=inputs)], prior,
                                    sample, targeted.route(None))
        _, roomy = request(344)
        header = roomy['messages'][1]['content'].split('\nFailures\n')[0] + '\nFailures\n'
        rich = roomy['messages'][1]['content'][len(header):]
        minimal = compact.render(job, prior, sample, 4096, minimum_only=True)
        fixed = paired_model.bound(roomy) - len(rich.encode()) + len(minimal.encode())
        cutoff = paired_budget.COMBINED_TOKENS - row['output_tokens'] - fixed - 64
        for extra in [0, 1, 351, 352]:
            profile, body = request(cutoff - extra)
            self.assertEqual(profile['max_tokens'], 64 + extra)
            self.assertEqual(body['options']['num_predict'], 64 + extra)
            self.assertTrue(body['messages'][1]['content'].endswith(minimal))
        with self.assertRaises(targeted.NoRoom):
            request(cutoff + 1)
