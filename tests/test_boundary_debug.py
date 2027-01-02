"""Independent public examples for bounded operator diagnosis."""
import hashlib
import json
import unittest
from unittest.mock import Mock

from aura.boundary_debug import repair


def checks(*examples):
    def evaluate(code):
        namespace = {}
        exec(code, namespace)
        return {str(n): namespace['f'](n) == expected for n, expected in examples}
    return evaluate


class BoundaryDebug(unittest.TestCase):
    def test_public_evidence_and_unchanged_trivia(self):
        draft = ('# 0 < n < 4\r\n'
                 'def f(π):\r\n'
                 '    return (0 <= π  # > example\r\n'
                 '            < 4)\r\n')
        evaluate = Mock(side_effect=checks((-1, False), (0, True), (4, True), (5, False)))
        patched, info = repair(draft, evaluate, max_candidates=2)
        self.assertEqual(patched, draft.replace('< 4)', '<= 4)'))
        self.assertEqual(info['edit'], dict(line=4, column=13, old='<', new='<='))
        self.assertEqual(info['fixed'], ['4'])
        self.assertEqual(info['preserved'], ['-1', '0', '5'])
        self.assertEqual(info['before'], {'-1': True, '0': True, '4': False, '5': True})
        self.assertEqual(info['after'], dict.fromkeys(info['before'], True))
        self.assertEqual(info['before_sha256'], hashlib.sha256(draft.encode()).hexdigest())
        self.assertEqual(info['after_sha256'], hashlib.sha256(patched.encode()).hexdigest())
        self.assertEqual(info['evaluations'], evaluate.call_count)
        self.assertEqual([c['failed'] for c in info['candidates']], [['0', '4'], []])
        self.assertEqual(info['candidates'][1]['sha256'], info['after_sha256'])
        self.assertEqual(info, json.loads(json.dumps(info)))

    def test_utf8_offsets_unary_signs_and_arithmetic(self):
        for draft, expected, cases in [
            ('def f(π): return π - -2', 'def f(π): return π + -2', [(0, -2), (4, 2)]),
            ('def f(π): return π + 10', 'def f(π): return π - 10', [(7, -3), (19, 9)]),
            ('def f(π): return (π) >= 0', 'def f(π): return (π) > 0', [(0, False), (1, True)]),
        ]:
            with self.subTest(draft=draft):
                self.assertEqual(repair(draft, checks(*cases))[0], expected)

    def test_equality_and_chained_upper_bound(self):
        for draft, expected, cases in [
            ('n == 7', 'n != 7', [(7, False), (8, True)]),
            ('n != 1', 'n == 1', [(0, False), (1, True)]),
            ('0 <= n < 65535', '0 <= n <= 65535', [(0, True), (65535, True), (65536, False)]),
        ]:
            with self.subTest(draft=draft):
                prefix = 'def f(n): return '
                self.assertEqual(repair(prefix + draft, checks(*cases))[0], prefix + expected)

    def test_import_guards_are_never_flipped(self):
        for guard in ('__name__ == "__main__"', '"__main__" == __name__'):
            draft = f'def f(n): return n == 2\nif {guard}: raise SystemExit()'
            with self.subTest(guard=guard):
                patched, info = repair(draft, checks((2, False)), max_candidates=1)
                self.assertEqual(patched, draft.replace('n == 2', 'n != 2'))
                self.assertEqual(len(info['candidates']), 1)

    def test_budget_cannot_hide_ambiguous_or_incomplete_search(self):
        draft = 'def f(n): return n >= 0 and n >= 0'
        probe = Mock(side_effect=checks((0, False), (1, True)))
        for budget in (True, 0, -1, 1, 2.0):
            with self.subTest(budget=budget), self.assertRaisesRegex(ValueError, 'budget'):
                repair(draft, probe, max_candidates=budget)
        probe.assert_not_called()
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            repair(draft, probe)
        with self.assertRaisesRegex(ValueError, 'no single edit'):
            repair(draft.replace('and', 'or'), probe)

    def test_regression_and_no_failure_cannot_earn_a_repair(self):
        draft = 'def f(x): return x + 1'
        with self.assertRaisesRegex(ValueError, 'no single edit'):
            repair(draft, checks((1, 2), (2, 1)))
        with self.assertRaisesRegex(ValueError, 'no failing'):
            repair(draft, checks((1, 2)))
        with self.assertRaisesRegex(ValueError, 'no supported'):
            repair('def f(x): return -x  # - 1', checks((3, 2)))

    def test_broken_outcomes_are_not_counterexamples(self):
        draft = 'def f(x): return x > 0'
        for bad in (None, {}, {'x': 1}, {1: False}, {' ': True}, ['x']):
            with self.subTest(result=bad), self.assertRaisesRegex(ValueError, 'invalid public'):
                repair(draft, lambda code: bad)
        fail, ok = {'edge': False}, {'edge': True}
        for sequence, reason in [
            ([fail, ok], 'inconsistent'),
            ([fail, fail, ok, fail], 'inconsistent'),
            ([fail, fail, {'other': True}, {'other': True}], 'inventory'),
        ]:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                repair(draft, Mock(side_effect=sequence))
        with self.assertRaises(TimeoutError):
            repair(draft, Mock(side_effect=[fail, fail, TimeoutError()]))
