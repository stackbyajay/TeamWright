"""Offline 0.5.7 regression controls. Source fixtures are evaluated in isolated children."""
from copy import deepcopy
import subprocess
import unittest
from unittest.mock import patch

from aura import calibration57, cases56, comparison_grade, evaluation57 as v, handoff56


IDS = ('def first_ids(ids): return list(dict.fromkeys(ids))',
       '''def first_ids(ids):
    out, seen = [], set()
    for key in ids:
        if key not in seen:
            seen.add(key)
            out.append(key)
    return out''')
LABELS = cases56.CASES['labels']
COVERED = 'def covered(spans, lo, hi): return sum(min(hi, b)-max(lo, a) for a,b in spans if a < hi)'


def public(case):
    return {k: case[k] for k in ('parts', 'public_checks')}


class Evaluation(unittest.TestCase):
    def test_language_scoped_to_current_children(self):
        for src in IDS:
            with self.subTest(src=src):
                answer = dict(cases56.REFERENCE['labels'], first_ids=src)
                self.assertEqual(v.public_helper(public(LABELS), 'first_ids', src)['passed'], 1)
                result = v.grade(LABELS, answer)
                self.assertEqual((result['status'], result['passed']), ('PASS', 15))
                old = handoff56.precheck(LABELS, 'first_ids', src)
                self.assertEqual(old['reason'], 'UNSUPPORTED_SYNTAX')
        for name in ('add', 'fromkeys'):
            self.assertNotIn(name, comparison_grade.base._METHODS)
            self.assertIn(name, v.language_guide())

    def test_classify_without_automatic_credit(self):
        for src, expected, reason in (
            ('def first_ids(ids): return list(dict.fromkeys(ids))[::-1]', 'FAIL', 'WRONG_ANSWER'),
            ('def first_ids(ids): return ids.copy().some_method()', 'UNSUPPORTED', 'UNSUPPORTED_SYNTAX'),
            ('def first_ids(ids): return 1 // 0', 'FAIL', 'RUNTIME_EXCEPTION'),
            ('def first_ids(ids): return', 'FAIL', 'WRONG_ANSWER'),
            ('def first_ids(ids, n): return ids', 'FAIL', 'SIGNATURE_MISMATCH'),
            ('def first_ids(ids): return [', 'FAIL', 'INVALID_PYTHON')):
            with self.subTest(src=src):
                result = v.public_helper(public(LABELS), 'first_ids', src)
                self.assertEqual((result['status'],result['reason'],result['passed']), (expected,reason,0))

    def test_dependency_probes_cannot_use_private_examples_for_feedback(self):
        for k,case in cases56.CASES.items():
            with self.subTest(case=k):
                with patch.object(v,'_run',wraps=v._run) as observe:
                    out = v.public_observations(public(case), cases56.REFERENCE[k])
                self.assertEqual(out['scope'], 'PUBLIC_ONLY')
                self.assertTrue(all(item['reason']=='PUBLIC_EXAMPLE_PASSED'
                                    for item in out['observations'].values()),out)
                self.assertEqual(len(observe.call_args_list),3)
                for call,part in zip(observe.call_args_list,case['parts'],strict=True):
                    mode, (entries, rows), count = call.args
                    self.assertEqual((mode,count,rows),('values',1,case['public_checks'][part['name']]))

    def test_public_block_and_no_unearned_consumer(self):
        out = v.public_observations(public(LABELS), {'first_ids':IDS[0]})['observations']
        self.assertEqual(out['qualify']['reason'],'MISSING_SOURCE')
        self.assertEqual(out['frequent']['reason'],'PREREQUISITE')
        empty = deepcopy(public(LABELS))
        empty['public_checks']['frequent'] = [[[[],1],[]]]
        out = v.public_observations(empty, cases56.REFERENCE['labels'])['observations']
        self.assertEqual(out['frequent']['reason'],'NEED_NONEMPTY_EXAMPLE')

    def test_public_example_does_not_establish_correct_order(self):
        # The advertised list is palindromic. Reversing before deduplication
        # accidentally works there but fails a held-out non-palindromic input.
        src = 'def first_ids(ids): return list(dict.fromkeys(ids[::-1]))'
        self.assertEqual(v.public_helper(public(LABELS),'first_ids',src)['status'],'PASS')
        report = v.grade(LABELS,dict(cases56.REFERENCE['labels'],first_ids=src))
        self.assertEqual(report['parts']['first_ids']['status'],'FAIL')
        self.assertEqual(report['parts']['frequent']['status'],'BLOCKED')

    def test_bypassed_helper_and_shadowing_block_full_credit(self):
        for body in ('return [clip(x+y,limit) for x,y in zip(a,b)]',
                     'pair_sums = lambda a,b: [x+y for x,y in zip(a,b)]\n    return [clip(x,limit) for x in pair_sums(a,b)]'):
            answers = dict(cases56.REFERENCE['mix'],mix_audio='def mix_audio(a,b,limit):\n    '+body)
            report = v.grade(cases56.CASES['mix'],answers)
            self.assertEqual(report['passed'],10)
            expected = 'MISSING_HELPER_CALL' if body.startswith('return') else 'SHADOWED_HELPER'
            self.assertEqual(report['parts']['mix_audio']['reason'],expected)

    def test_window_boundaries_are_distinct_from_old_totals(self):
        base = deepcopy(cases56.CASES['outages'])
        case = calibration57.windows()
        self.assertEqual(case['checks'],base['checks'])
        rows = case['boundary_checks']['covered']
        for (spans,lo,hi),expected in rows:
            self.assertEqual(sum(any(a<=i<b for a,b in spans) for i in range(lo,hi)),expected)
        good = v.grade(case,cases56.REFERENCE['outages'])
        self.assertEqual((good['status'],good['passed'],good['total']),('PASS',20,20))
        for src in (COVERED, COVERED.replace('return sum(', 'return max(0, sum(')+')'):
            wrong = v.grade(case,dict(cases56.REFERENCE['outages'],covered=src))
            self.assertEqual(wrong['parts']['covered']['passed'],5)
            self.assertEqual(wrong['boundary']['covered']['status'],'FAIL')
            self.assertEqual(wrong['parts']['uptime']['status'],'BLOCKED')
            self.assertEqual(wrong['total'],20)
        self.assertEqual(cases56.CASES['outages'],base)

    def test_missing_and_unsupported_are_distinct(self):
        case = calibration57.windows()
        missing = v.grade(case,{})
        self.assertEqual((missing['status'],missing['total'],missing['passed']),('BLOCKED',20,0))
        unsupported = v.grade(LABELS,dict(cases56.REFERENCE['labels'],
                                        first_ids='def first_ids(ids): return ids.unknown()'))
        self.assertEqual(unsupported['status'],'UNSUPPORTED')
        self.assertEqual(unsupported['parts']['frequent']['status'],'BLOCKED')

    def test_shape_and_failure_controls(self):
        case = calibration57.windows()
        case['boundary_checks']['covered'][0][0].pop()
        with self.assertRaises(ValueError):
            v.grade(case,{})
        with self.assertRaises(ValueError):
            v.public_helper(public(LABELS),'frequent','wrong')
        for code in (0,41,47,65,71,99):
            with patch.object(v.subprocess,'run',return_value=subprocess.CompletedProcess([],code)):
                self.assertEqual(v.public_helper(public(LABELS),'first_ids',IDS[0])['status'],'ERROR')
        with patch.object(v.subprocess,'run',side_effect=subprocess.TimeoutExpired('x',5)):
            self.assertEqual(v.public_helper(public(LABELS),'first_ids',IDS[0])['status'],'ERROR')

    def test_aliased_calls_are_executed_and_both_results_must_matter(self):
        prefix = 'def mix_audio(a,b,limit):\n    sums=pair_sums\n    adjust=clip\n    '
        case = cases56.CASES['mix']
        scenarios = [
            ('return [adjust(x,limit) for x in sums(a,b)]', 'PASS','ALL_CHECKS_PASSED'),
            ('return [adjust(x+y,limit) for x,y in zip(a,b)]', 'FAIL','MISSING_HELPER_CALL'),
            ('sums(a,b)\n    return [adjust(x+y,limit) for x,y in zip(a,b)]',
             'FAIL','UNUSED_HELPER_RESULT'),
            ('sums=lambda left,right: []\n    return sums(a,b)', 'UNSUPPORTED','UNSUPPORTED_SYNTAX'),
            ('return [adjust(x,limit) for x in sums(a,b).unlisted()]',
             'UNSUPPORTED','UNSUPPORTED_SYNTAX'),
        ]
        for body, status, reason in scenarios:
            with self.subTest(body=body):
                answer = dict(cases56.REFERENCE['mix'],mix_audio=prefix+body)
                grade = v.grade(case,answer)
                self.assertEqual((grade['status'],grade['parts']['mix_audio']['reason']),
                                 (status,reason))
                if status == 'PASS':
                    self.assertEqual(grade['passed'],15)
                    self.assertEqual(v.public_observations(public(case),answer)
                                     ['observations']['mix_audio']['status'],'PASS')
