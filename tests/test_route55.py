"""Controls for the one-model role comparison. No worker or provider calls."""
from copy import deepcopy
from itertools import permutations
import json
import unittest
from unittest.mock import patch

from aura import comparison_route as plan
from aura.comparison_cases import CASES
from aura.engineering import digest


class RoleComparison(unittest.TestCase):
    def test_preregistered_assignment_order_and_matched_control(self):
        expected = {
            'ring': ('bounds', 'sequence', 'summary'),
            'alarm': ('sequence', 'summary', 'bounds'),
            'dispatch': ('summary', 'bounds', 'sequence'),
        }
        self.assertEqual(CASES.keys(), expected.keys())
        for key, case in CASES.items():
            with self.subTest(case=key):
                solo, fixed, dynamic = (plan.route(case, a) for a in ('solo', 'fixed', 'dynamic'))
                self.assertEqual(solo['contract_id'], fixed['contract_id'])
                self.assertEqual(fixed['contract_id'], dynamic['contract_id'])
                self.assertEqual(fixed['declaration'], dynamic['declaration'])
                self.assertEqual(fixed['declaration']['identity'], solo['declaration']['identity'])
                for result, owners in [(solo, ('generalist',) * 3),
                                       (fixed, expected['ring']), (dynamic, expected[key])]:
                    self.assertEqual(list(result['assignments']), [p['name'] for p in case['parts']])
                    self.assertEqual(tuple(result['assignments'].values()), owners)
                    self.assertEqual(json.loads(json.dumps(result, allow_nan=False)), result)
                    self.assertFalse(result['qualification'] or result['dispatch'])
        for brief in plan.BRIEFS.values():
            self.assertTrue(0 < len(brief.encode()) <= 110)

    def test_consults_the_real_planner_only_for_dynamic_without_records(self):
        with patch('aura.routing.plan', wraps=plan.routing.plan) as planner:
            plan.route(CASES['ring'], 'solo')
            plan.route(CASES['ring'], 'fixed')
            planner.assert_not_called()
            dynamic = plan.route(CASES['ring'], 'dynamic')
            planner.assert_called_once()
        self.assertEqual(planner.call_args.args[0]['records'], [])
        policy = planner.call_args.kwargs['delegation']
        self.assertEqual((policy['history'], policy['performance']), ([], {}))
        identity = digest(dict(kind='ollama', model='qwen2.5-coder:3b',
                               endpoint='http://127.0.0.1:11555/api/chat'))
        route = dynamic['routing']
        self.assertFalse(route['delegation']['hosted_enabled'])
        for task, assignment in route['assignments'].items():
            self.assertEqual(assignment['fingerprint'], identity)
            self.assertEqual((assignment['mode'], assignment['evidence']), ('TRIAL', []))
            row = route['delegation']['tasks'][task]
            self.assertEqual(row['preference'], [dynamic['assignments'][row['module']]])
            self.assertEqual(row['selected'], assignment['profile'])

    def test_skill_permutations_ignore_function_sort_order_and_hidden_data(self):
        case = deepcopy(CASES['ring'])
        case['checks'] = object()  # Cannot enter JSON or influence planning.
        case['parts'][0]['name'] = 'z'
        case['parts'][1]['name'] = 'a'
        case['parts'][2]['needs'] = ['z', 'a']
        for skills in permutations(plan.ROLES):
            for part, skill in zip(case['parts'], skills):
                part['skill'] = skill
            a = plan.route(case, 'dynamic')
            self.assertEqual(tuple(a['assignments'].values()), skills)
            self.assertEqual(tuple(plan.route(case, 'fixed')['assignments'].values()), plan.ROLES)
            self.assertEqual(a, plan.route(dict(parts=case['parts']), 'dynamic'))

    def test_no_cross_arm_state_and_freeze_the_public_specs(self):
        case = deepcopy(CASES['alarm'])
        before = plan.route(case, 'dynamic')
        plan.route(case, 'fixed')['declaration']['roster'].clear()
        self.assertEqual(before, plan.route(case, 'dynamic'))
        self.assertEqual(case, CASES['alarm'])
        case['parts'][1]['spec'] += ' Changed.'
        self.assertNotEqual(before['contract_id'], plan.route(case, 'dynamic')['contract_id'])

    def test_invalid_contract_and_missing_plan_cannot_fall_back_to_fixed(self):
        for index, changes in [(1, {'skill': 'bounds'}), (1, {'skill': 'other'}),
                               (2, {'needs': []}), (0, {'needs': ['ring_report']}),
                               (2, {'name': 'ring_slots'}), (2, {'spec': None})]:
            case = deepcopy(CASES['ring'])
            case['parts'][index].update(changes)
            for arm in ('solo', 'fixed', 'dynamic'):
                with self.subTest(changes=changes, arm=arm), self.assertRaises(ValueError):
                    plan.route(case, arm)
        with self.assertRaises(ValueError):
            plan.route(CASES['ring'], 'fallback')
        with patch('aura.routing.plan', return_value=({'assignments': {}}, ['no worker'])):
            with self.assertRaisesRegex(ValueError, 'incomplete'):
                plan.route(CASES['ring'], 'dynamic')

    def test_loopback_required_even_for_the_control(self):
        with patch.object(plan, 'ENDPOINT', 'https://provider.invalid/api/chat'):
            for arm in ('solo', 'fixed', 'dynamic'):
                with self.assertRaises(ValueError):
                    plan.route(CASES['dispatch'], arm)
