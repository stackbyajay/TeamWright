"""Check the six contracts without inference. Only grade in isolated children."""
import ast
import json
import unittest

from aura import comparison, comparison_grade
from aura.cases56 import CASES, REFERENCE
from aura.comparison_cases import REFERENCE as PREVIOUS


class Contracts56(unittest.TestCase):
    def test_level_order_skills_and_dependencies(self):
        self.assertEqual(list(CASES), ['mix', 'stock', 'blocks', 'labels', 'outages', 'bursts'])
        self.assertEqual(list(CASES), list(REFERENCE))
        self.assertEqual([case['level'] for case in CASES.values()],
                         ['simple'] * 2 + ['medium'] * 2 + ['complex'] * 2)
        self.assertEqual(json.loads(json.dumps(CASES)), CASES)
        used = {name for sources in PREVIOUS.values() for name in sources}
        skills = ['bounds', 'sequence', 'summary']
        for key, case in CASES.items():
            names = [p['name'] for p in case['parts']]
            self.assertTrue(used.isdisjoint(names))
            used.update(names)
            self.assertEqual(names, list(REFERENCE[key]))
            self.assertEqual(names, list(case['public_checks']))
            self.assertEqual(names, list(case['checks']))
            self.assertEqual([p['needs'] for p in case['parts']], [[], [], names[:2]])
            self.assertEqual([p['skill'] for p in case['parts']], skills)
            skills = skills[1:] + skills[:1]

    def test_contract_signatures_and_calls(self):
        for key, case in CASES.items():
            for part in case['parts']:
                name = part['name']
                fn, = ast.parse(REFERENCE[key][name]).body
                self.assertIsInstance(fn, ast.FunctionDef)
                self.assertEqual(fn.name, name)
                self.assertTrue(part['spec'].startswith(f'{name}({ast.unparse(fn.args)}):'))
                calls = {n.func.id for n in ast.walk(fn)
                         if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
                self.assertEqual(calls.intersection(REFERENCE[key]), set(part['needs']))
                for helper in part['needs']:
                    self.assertIn(helper, part['spec'])
                for args, _ in case['checks'][name] + case['public_checks'][name]:
                    self.assertEqual(len(args), len(fn.args.args))

    def test_one_advertised_example_and_five_distinct_hidden_inputs(self):
        for case in CASES.values():
            for part in case['parts']:
                name = part['name']
                _, example = part['spec'].split('Example: ')
                invocation, result = example.removesuffix('.').split(' -> ')
                call = ast.parse(invocation, mode='eval').body
                self.assertEqual(call.func.id, name)
                args = [ast.literal_eval(arg) for arg in call.args]
                self.assertEqual(case['public_checks'][name], [[args, ast.literal_eval(result)]])
                hidden = case['checks'][name]
                self.assertEqual(len(hidden), 5)
                self.assertEqual(len({json.dumps(row[0]) for row in hidden}), 5)
                self.assertNotIn(args, [row[0] for row in hidden])
                self.assertGreater(len({json.dumps(row[1]) for row in hidden}), 1)

    def test_base_team_prompts_leave_room_for_handoff(self):
        for key, case in CASES.items():
            for arm in ('fixed', 'dynamic'):
                calls = comparison._arm(key, case, arm)['calls']
                self.assertLessEqual(sum(c['input_bound'] + c['tokens'] for c in calls), 5000)

    def test_hidden_references_in_frozen_grader(self):
        for key, case in CASES.items():
            with self.subTest(key=key):
                grade = comparison_grade.grade(case, REFERENCE[key])
                self.assertEqual((grade['status'], grade['passed']), ('PASS', 15), grade)

    def test_public_examples_in_frozen_grader(self):
        for key, case in CASES.items():
            # Reuse four private rows to keep the grader's five-row interface.
            checks = {name: rows + case['checks'][name][:4]
                      for name, rows in case['public_checks'].items()}
            with self.subTest(key=key):
                grade = comparison_grade.grade(dict(case, checks=checks), REFERENCE[key])
                self.assertEqual((grade['status'], grade['passed']), ('PASS', 15), grade)

    def test_each_helper_output_changes_the_integrated_answer(self):
        # Select a nonempty private integration. For each helper, substitute a
        # valid alternate return value and predict the changed answer exactly.
        probes = {
            'mix': (2, (2, [2, 2, 2]), ([1, 0, -4], [1, 0, -4])),
            'stock': (3, ([0, 3, 3], [[0, 1, 2], 9]), (8, [[1, 2], 8])),
            'blocks': (2, (0, [0, 2, 4]), ([[-2, 2], [-4, 0], [8]], [0, 2, 4])),
            'labels': (2, (2, [[7, 2], [1, 2], [4, 2]]), ([1, 7, 4], [[1, 3], [7, 2]])),
            'outages': (2, ([[1, 4], [9, 12]], [3, 5, 3]), (0, [5, 8, 6])),
            'bursts': (1, (1, [2, 4, 5]), ([[0, 1], [1, 5]], [1, 5, 13])),
        }
        self.assertEqual(set(probes), set(CASES))
        for key, (index, left, right) in probes.items():
            checks = CASES[key]['checks']
            *helpers, final = checks
            args, answer = checks[final][index]
            for name, (alternate, expected) in zip(helpers, [left, right], strict=True):
                with self.subTest(key=key, name=name):
                    self.assertNotEqual(expected, answer)
                    sources = REFERENCE[key].copy()
                    header = sources[name].splitlines()[0]
                    sources[name] = f'{header}\n    return {alternate!r}\n'
                    entries = [(fn, len(checks[fn][0][0]), src) for fn, src in sources.items()]
                    # Only exercise integration, leaving the standalone helper
                    # tests and the original scoring fixtures unchanged.
                    grade = comparison_grade._grade_part(entries, [[args, expected]] * 5)
                    self.assertEqual(grade['status'], 'PASS', grade)
