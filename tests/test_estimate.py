from copy import deepcopy
from itertools import product
import unittest

from aura.estimate import estimate, planning_ceiling
from aura.organisation import assemble


def plan(edges, cap=2, minutes=None, review=(1, 1), integration=(1, 1)):
    jobs = {k: dict(needs=list(v)) for k, v in edges.items()}
    effort = {k: [1, 1] for k in jobs} if minutes is None else minutes
    return estimate(jobs, cap, effort, review, integration)


class Estimates(unittest.TestCase):
    def test_single(self):
        result = plan({'a': ''}, 4, {'a': [2, 5]}, [2, 3], [1, 2])
        self.assertEqual(result['staffing'], dict(managers=2, manager_roles={
            'coordinator': 1, 'programme-manager': 1, 'engineering-lead': 0, 'domain-lead': 0},
            engineers=1, reviewers=1, cap=4, peak_builders=1))
        self.assertEqual(result['low']['elapsed_minutes'], 5)
        self.assertEqual(result['high']['elapsed_minutes'], 10)

    def test_chain_out_of_order(self):
        result = plan({'c': 'b', 'b': 'a', 'a': ''}, 3)
        self.assertEqual(result['staffing']['peak_builders'], 1)
        row = result['high']
        self.assertEqual(row['critical_path'], list('abc'))
        self.assertEqual(row['critical_path_minutes'], 7)
        self.assertEqual(row['elapsed_minutes'], 7)
        self.assertEqual(row['effort_minutes'], 7)

    def test_serial_review_occupies_cap(self):
        row = plan({'a': '', 'b': '', 'c': ''}, 2, review=[2, 5])['low']
        self.assertEqual(row['schedule'], {
            'a': dict(start=0, submit=1, review=1, verified=3),
            'b': dict(start=0, submit=1, review=3, verified=5),
            'c': dict(start=3, submit=4, review=5, verified=7)})
        self.assertEqual(row['integration_start'], 7)
        self.assertEqual(row['elapsed_minutes'], 8)
        self.assertEqual(row['effort_minutes'], 10)
        self.assertEqual(row['critical_path_minutes'], 4)

    def test_first_eligible_after_review(self):
        row = plan({'a': 'c', 'b': '', 'c': '', 'd': '', 'e': 'ab'}, 2,
                   {k: [n, n] for k, n in zip('abcde', (2, 6, 3, 3, 1))})['low']
        # b and a submit at time 6. b was dispatched first.
        self.assertEqual(row['schedule']['a']['start'], 4)
        self.assertEqual(row['schedule']['b']['review'], 6)
        self.assertEqual(row['schedule']['a']['review'], 7)
        self.assertEqual(row['schedule']['d']['start'], 7)
        self.assertEqual(row['schedule']['e']['start'], 8)
        self.assertEqual(row['critical_path_minutes'], 10)
        self.assertEqual(row['elapsed_minutes'], 12)

    def test_input_scenarios_can_change_review_order(self):
        # A longer build for b creates a tie, so a can unlock c one minute sooner.
        result = plan({'a': '', 'b': '', 'c': 'a'}, 2,
                      {'a': [2, 2], 'b': [1, 2], 'c': [5, 5]}, [2, 2])
        self.assertEqual(result['low']['elapsed_minutes'], 13)
        self.assertEqual(result['high']['elapsed_minutes'], 12)

    def test_tree_sizes_and_cap(self):
        for n in range(1, 13):
            for cap in range(1, 5):
                edges = {str(i): '' for i in range(n)}
                result = plan(edges, cap)
                people = assemble(edges)['people']
                staff = result['staffing']
                self.assertEqual(staff['managers'] + n + 1, len(people))
                self.assertEqual(staff['manager_roles']['domain-lead'],
                                 sum(p['role'] == 'domain-lead' for p in people.values()))
                self.assertEqual(staff['engineers'], n)
                self.assertEqual(staff['peak_builders'], min(n, cap))
                expected = 2*n+1 if cap == 1 else n+2
                self.assertEqual(result['high']['elapsed_minutes'], expected)

    def test_invalid_graph(self):
        for edges in ({}, {'a': 'b'}, {'a': 'a'}, {'a': 'b', 'b': 'a'},
                      {'a': '', 'b': 'aa'}, {str(i): '' for i in range(13)}):
            with self.assertRaises(ValueError):
                plan(edges)

    def test_invalid_time_or_cap(self):
        for pair in ([True, 3], [2, False], [1.0, 2], [-1, 3], [0, 1],
                     [4, 2], '12', [2], [], [1, 2, 3], None):
            with self.assertRaises(ValueError):
                plan({'a': ''}, minutes={'a': pair})
            with self.assertRaises(ValueError):
                plan({'a': ''}, review=pair)
            with self.assertRaises(ValueError):
                plan({'a': ''}, integration=pair)
        for cap in (0, 5, True, 1.5):
            with self.assertRaises(ValueError):
                plan({'a': ''}, cap)
        for minutes in ({}, {'z': [1, 2]}, {'a': [1, 2], 'b': [1, 2]}):
            with self.assertRaises(ValueError):
                plan({'a': ''}, minutes=minutes)

    def test_deterministic_no_mutation(self):
        args = ({'a': {'needs': []}, 'b': {'needs': ['a']}}, 2,
                {'a': [2, 3], 'b': [1, 5]}, [2, 3], [1, 4])
        original = deepcopy(args)
        self.assertEqual(estimate(*args), estimate(*args))
        self.assertEqual(args, original)


class PlanningCeiling(unittest.TestCase):
    def test_mixed_build_times_exceed_both_scenarios(self):
        jobs = {'restore': {'needs': []}, 'measure': {'needs': []},
                'render': {'needs': ['restore']}}
        args = jobs, 2, {'restore': [1, 2], 'measure': [1, 2], 'render': [2, 2]}, [2, 2], [1, 1]
        endpoints = estimate(*args)
        self.assertEqual([endpoints[k]['elapsed_minutes'] for k in ('low', 'high')], [8, 9])
        self.assertGreaterEqual(planning_ceiling(*args), 10)

    def test_enumerated_mixed_inputs(self):
        # Exercise all eight dependency graphs with topological order a,b,c.
        # Dispatch order deliberately differs. Include intermediate build times.
        for ab, ac, bc in product((False, True), repeat=3):
            jobs = {'c': {'needs': ['a']*ac + ['b']*bc},
                    'a': {'needs': []}, 'b': {'needs': ['a']*ab}}
            for cap in (1, 2, 3):
                effort = {k: [1, 3] for k in jobs}
                ceiling = planning_ceiling(jobs, cap, effort, [1, 2], [1, 2])
                self.assertLessEqual(ceiling, 17)
                for durations in product((1, 2, 3), repeat=3):
                    fixed = {k: [d, d] for k, d in zip(jobs, durations)}
                    for review in ([1, 1], [2, 2]):
                        result = estimate(jobs, cap, fixed, review, [2, 2])
                        self.assertLessEqual(result['high']['elapsed_minutes'], ceiling)

    def test_full_capacity(self):
        jobs = {str(i): {'needs': []} for i in range(12)}
        effort = {key: [1, 2] for key in jobs}
        self.assertEqual(planning_ceiling(jobs, 1, effort, [1, 2], [1, 2]), 50)
        self.assertEqual(planning_ceiling(jobs, 4, effort, [1, 2], [1, 2]), 28)
