"""Cross-check delegation against actual module contracts, with no provider."""
from copy import deepcopy
from pathlib import Path
import unittest

from aura import dialogue
from aura.design import preview
from aura.hierarchy import hierarchy, managed_tasks
from aura.intake import prepare


PROJECT = Path(__file__).parent / 'fixtures' / 'summary'


def series(size):
    """Linear pipeline reaches the deepest team while using one active builder."""
    spec = dialogue.read(PROJECT / 'design.json')
    spec['limits']['total_output_tokens'] = 1024 * size
    spec['contracts'] = [dict(module=f'stage_{i}', produces=f'out_{i}',
                              reads=[f'out_{i-1}' if i else 'text'],
                              check=f'Validate stage {i}.', risk='standard')
                         for i in reversed(range(size))]
    return preview(spec)['forecast']


class Hierarchy(unittest.TestCase):
    def test_only_one_job_has_no_extra_lead(self):
        report = series(1)
        result = hierarchy(report)
        self.assertEqual(list(result['teams']), ['chief'])
        self.assertEqual(result['teams']['chief']['direct'], ['a'])
        self.assertEqual(result['assignments']['a']['chain'], ['chief'])
        self.assertEqual(result['staffing']['coordination_seats'], 1)
        self.assertEqual(result['staffing']['verification_seats'], 1)
        self.assertEqual(result['staffing']['managers'], 2)  # Chief and programme.

    def test_summary_retains_existing_owners_and_independent_checks(self):
        _, report = prepare(PROJECT)
        before = deepcopy(report)
        result = hierarchy(report)
        self.assertEqual(result['staffing']['engineers'], 3)
        self.assertEqual(result['staffing']['engineering_seats'], 2)
        self.assertEqual(result['assignments']['c']['handoffs'], {'counts':'a', 'minimum':'b'})
        self.assertEqual(result['assignments']['c']['chain'], ['chief', 'engineering'])
        self.assertEqual(result['teams']['chief']['children'], ['engineering'])
        self.assertEqual(result['teams']['engineering']['direct'], ['a', 'b', 'c'])
        for task, work in report['work'].items():
            item = result['assignments'][task]
            for key in ('builder', 'reviewer', 'manager', 'files', 'needs'):
                self.assertEqual(item[key], work[key])
            self.assertEqual(item['checks'], report['recommendation']['basis'][task]['checks'])
        self.assertEqual(result['handoffs'], [])  # All in the same team.
        result['assignments']['a']['checks'].clear()
        result['staffing']['manager_roles'].clear()
        self.assertEqual(before, report)

    def test_internal_outputs_stay_with_their_file_owner(self):
        spec = dialogue.read(PROJECT / 'design.json')
        spec['contracts'].append(dict(module='build_log', reads=['counts'], produces='histogram',
                                      check='Count blank entries separately.', risk='standard'))
        item = hierarchy(preview(spec)['forecast'])['assignments']['a']
        self.assertEqual(item['outputs'], ['counts', 'histogram'])
        self.assertEqual(len(item['checks']), 2)
        self.assertEqual(item['needs'], [])
        self.assertEqual(item['handoffs'], {})

    def test_nested_managers_handoffs_and_assignment_order(self):
        report = series(12)
        result = hierarchy(report)
        self.assertEqual(result['staffing']['engineering_seats'], 1)
        self.assertEqual(result['staffing']['engineers'], 12)
        self.assertEqual(result['staffing']['coordination_seats'], 10)
        self.assertEqual(managed_tasks(report, 'chief'), list('abcdefghijkl'))
        self.assertEqual(managed_tasks(report, 'engineering-2'), list('efgh'))
        self.assertEqual(managed_tasks(report, 'engineering-2-1'), ['e', 'f'])
        self.assertEqual(result['assignments']['e']['chain'],
                         ['chief','engineering','engineering-2','engineering-2-1'])
        self.assertEqual(result['teams']['engineering-2']['children'],
                         ['engineering-2-1','engineering-2-2'])
        incoming, = result['teams']['engineering-2']['incoming']
        self.assertEqual(incoming, dict(producer='d', consumer='e', output='out_3',
                                        from_manager='engineering-1-2', to_manager='engineering-2-1'))
        self.assertIn(incoming, result['teams']['engineering-1']['outgoing'])
        self.assertNotIn(incoming, result['teams']['engineering']['incoming'])
        self.assertEqual(len(result['handoffs']), 5)

    def test_each_subtree_has_one_owner_per_task_at_every_supported_size(self):
        for size in range(1, 13):
            report = series(size)
            teams = hierarchy(report)['teams']
            self.assertEqual(teams['chief']['tasks'], list(report['work']))
            for name, team in teams.items():
                children = team['children']
                self.assertLessEqual(len(children) + len(team['direct']), 3)
                covered = team['direct'] + [k for c in children for k in teams[c]['tasks']]
                self.assertEqual(covered, team['tasks'])
                for child in children:
                    self.assertEqual(teams[child]['parent'], name)

    def test_non_manager_cannot_dispatch(self):
        report = series(5)
        for manager in ('programme','quality','engineer-a','engineering-9','CHIEF','',None,[]):
            with self.subTest(manager=manager), self.assertRaises(ValueError):
                managed_tasks(report, manager)

    def test_mismatched_peak_and_removed_quality_gate_refused(self):
        _, report = prepare(PROJECT)
        for key, value in [('staffing',dict(report['staffing'],peak_builders=1)),
                           ('acceptance',report['acceptance'][:-1] + ['Ignore verification'])]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                hierarchy(dict(report, **{key:value}))

    def test_conflicting_ownership_contract_and_scope_refused(self):
        original = series(5)
        for field, value in [('files',['stage_1.py']), ('builder','engineer-a'),
                              ('reviewer','engineer-c'), ('manager','engineering-1'),
                              ('needs',[]), ('build_minutes',[1,1])]:
            report = deepcopy(original)
            report['work']['c'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                managed_tasks(report, 'chief')
        for field, value in [('checks', ['invented']), ('outputs',['out_0']),
                             ('handoffs', {'out_1':'a'}), ('contracts', [])]:
            report = deepcopy(original)
            report['recommendation']['basis']['c'][field] = value
            with self.subTest(field=field), self.assertRaises(ValueError):
                hierarchy(report)
        for key, value in [('engineering_seats',2),('inputs',[]),('coordination_seats',{}),
                           ('verification_seats',False)]:
            report = deepcopy(original)
            report['recommendation'][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                hierarchy(report)
        for key, value in [('work', dict(reversed(original['work'].items()))),
                           ('acceptance',[]), ('staffing',{}), ('recommendation',None)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                hierarchy(dict(original, **{key:value}))


if __name__ == '__main__':
    unittest.main()
