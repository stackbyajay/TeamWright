"""Exercise the recovery controls without the coordinator or a model provider."""
import unittest

from aura.engineering import ROOT, integrate, verify
from aura.intake import prepare


PROJECT = ROOT / 'examples/recovery'


class RecoveryFixture(unittest.TestCase):
    def setUp(self):
        self.plan, self.scope = prepare(PROJECT)
        self.jobs = self.plan['jobs']
        self.reference = {
            task: self.sources(job, 'reference') for task, job in self.jobs.items()
        }

    @staticmethod
    def sources(job, folder):
        return {name: (PROJECT / folder / name).read_text(encoding='utf-8')
                for name in job['files']}

    def test_scope_and_dependency_order(self):
        self.assertEqual(list(self.jobs), ['a', 'b', 'c'])
        self.assertEqual([job['needs'] for job in self.jobs.values()], [[], ['a'], []])
        self.assertEqual(self.scope['status'], 'AWAITING_CONFIRMATION')
        self.assertEqual(self.scope['questions'], {})
        self.assertEqual(self.scope['staffing']['cap'], 2)
        self.assertEqual(self.scope['staffing']['reviewers'], 1)
        for bound, minutes in [('low', 20), ('high', 40)]:
            schedule = self.scope[bound]['schedule']
            self.assertEqual(self.scope[bound]['elapsed_minutes'], minutes)
            self.assertEqual(schedule['a']['start'], 0)
            self.assertEqual(schedule['c']['start'], 0)
            self.assertEqual(schedule['b']['start'], schedule['a']['verified'])

    def check_component(self, task, files):
        assignment = self.scope['work'][task]
        result = verify(self.jobs[task], task, dict(ticket=task, files=files),
                        builder=assignment['builder'], reviewer=assignment['reviewer'])
        self.assertEqual(result['baseline']['status'], 'FAIL', result)
        self.assertEqual(result['status'], 'PASS', result)
        self.assertEqual(result['public']['status'], 'PASS')
        self.assertEqual(result['private']['status'], 'PASS')

    def test_reference_fixes_every_starter_and_integrates(self):
        for task, files in self.reference.items():
            with self.subTest(task=task):
                self.check_component(task, files)
        result = integrate(self.jobs, self.reference, self.plan['final'])
        self.assertEqual(result['status'], 'PASS', result)
        self.assertEqual(result['suites']['integrated']['ran'], 4)

    def test_negative_renderer_fails_only_at_integration(self):
        alternate = self.sources(self.jobs['c'], 'negative')
        self.check_component('c', alternate)
        result = integrate(self.jobs, self.reference | {'c': alternate}, self.plan['final'])
        self.assertEqual(result['status'], 'FAIL', result)
        self.assertEqual(result['reason'], 'integrated')
        for task in self.jobs:
            for kind in ('public', 'private'):
                self.assertEqual(result['suites'][f'{task}/{kind}']['status'], 'PASS')
        final = result['suites']['integrated']
        self.assertEqual(final['ran'], 4)
        self.assertEqual(final['failed_ids'], ['test_integrated.BuildReport.test_skipped_only'])
        self.assertEqual(final['error_ids'], [])
