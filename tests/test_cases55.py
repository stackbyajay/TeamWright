"""Check the author's reference functions and literal cases, never model responses."""
import ast
from copy import deepcopy
from itertools import product
import json
import unittest

from aura.comparison_cases import CASES, REFERENCE


def _trusted(case):
    namespace = {}
    # Only the bundled constants from the fixture author are executable here.
    exec('\n'.join(REFERENCE[case].values()), namespace)
    return namespace


class ComparisonContracts(unittest.TestCase):
    def test_public_contracts(self):
        self.assertEqual(list(CASES), ['ring', 'alarm', 'dispatch'])
        self.assertEqual(list(REFERENCE), list(CASES))
        self.assertEqual(json.loads(json.dumps(CASES)), CASES)
        names = set()
        skills = ['bounds', 'sequence', 'summary']
        for case, record in CASES.items():
            self.assertEqual(set(record), {'title', 'parts', 'checks'})
            self.assertEqual([part['skill'] for part in record['parts']], skills)
            skills = skills[1:] + skills[:1]
            order = [part['name'] for part in record['parts']]
            self.assertEqual(order, list(record['checks']))
            self.assertEqual(order, list(REFERENCE[case]))
            self.assertEqual([part['needs'] for part in record['parts']], [[], [], order[:2]])
            for part in record['parts']:
                self.assertEqual(set(part), {'name', 'skill', 'needs', 'spec'})
                name = part['name']
                self.assertNotIn(name, names)
                names.add(name)
                self.assertLessEqual(len(part['spec'].encode('utf-8')), 400)
                compiler_input = ast.parse(REFERENCE[case][name])
                fn, = compiler_input.body
                self.assertIsInstance(fn, ast.FunctionDef)
                self.assertFalse(fn.decorator_list)
                self.assertFalse(any(isinstance(n, (ast.Import, ast.ImportFrom)) for n in ast.walk(fn)))
                self.assertEqual(fn.name, name)
                self.assertTrue(part['spec'].startswith(name + '(' + ast.unparse(fn.args) + '):'))
                calls = {n.func.id for n in ast.walk(fn)
                         if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
                self.assertEqual(calls.intersection(order), set(part['needs']))

    def test_public_examples_match_but_are_held_out_of_scoring(self):
        for case, record in CASES.items():
            funcs = _trusted(case)
            for part in record['parts']:
                name = part['name']
                example = part['spec'].split('Example: ')[1].removesuffix('.')
                invocation, expected = example.split(' -> ')
                call = ast.parse(invocation, mode='eval').body
                self.assertEqual(call.func.id, name)
                args = list(map(ast.literal_eval, call.args))
                self.assertEqual(json.dumps(funcs[name](*args)), json.dumps(ast.literal_eval(expected)))
                self.assertNotIn(args, [row[0] for row in record['checks'][name]])

    def test_private_data_has_five_distinct_checks_per_function(self):
        for case, record in CASES.items():
            funcs = _trusted(case)
            for name, checks in record['checks'].items():
                self.assertEqual(len(checks), 5)
                self.assertEqual(len({json.dumps(args) for args, _ in checks}), 5)
                for args, expected in checks:
                    with self.subTest(name=name, args=args):
                        answer = funcs[name](*deepcopy(args))
                        self.assertEqual(json.dumps(answer), json.dumps(expected))

    def test_dma_against_explicit_slot_ownership(self):
        report = _trusted('ring')['ring_report']
        for size, written in product(range(1, 7), range(20)):
            latest = {i % size: i for i in range(written)}
            for read in range(written + 1):
                slots = [i % size for i in range(read, written) if latest[i % size] == i]
                self.assertEqual(report(written, read, size),
                                 [slots, written - read - len(slots)])

    def test_alarm_against_latest_decisive_sample(self):
        report = _trusted('alarm')['alarm_report']
        for samples in product(range(5), repeat=4):
            states = []
            for i in range(1, len(samples) + 1):
                decisive = [x for x in samples[:i] if x <= 1 or x >= 3]
                states.append(int(bool(decisive) and decisive[-1] >= 3))
            first = next((i for i, state in enumerate(states) if state), -1)
            self.assertEqual(report(list(samples), 1, 3), [states, first])
        self.assertIsNone(report([], 0, 0))
        self.assertIsNone(report([], 2, 1))

    def test_dispatch_against_stable_priority_buckets(self):
        dispatch = _trusted('dispatch')['dispatch_jobs']
        for priorities in product((-1, 0, 1), repeat=3):
            order = [i for level in (1, 0, -1)
                     for i, p in enumerate(priorities) if p == level]
            for costs in product((1, 3), repeat=3):
                for capacity in range(7):
                    result = []
                    for i in order:
                        if costs[i] + sum(costs[j] for j in result) <= capacity:
                            result.append(i)
                    self.assertEqual(dispatch(list(priorities), list(costs), capacity), result)

    def test_checks_reject_plausible_bookkeeping_errors(self):
        # Concrete wrong behaviours without executing any proposed module.
        wrong = {
            'ring': ('ring_report', [[31, 5, 6], [[5, 0, 1, 2, 3, 4], 20]]),
            'alarm': ('alarm_trace', [[[2, 1, 0, 1, 2], 0, 2], [0, 0, 0, 0, 0]]),
            'dispatch': ('fit_costs', [[[5, 4, 2], 4], []]),
        }
        for case, (name, (inputs, bad)) in wrong.items():
            expected, = [result for args, result in CASES[case]['checks'][name] if args == inputs]
            self.assertNotEqual(expected, bad)
