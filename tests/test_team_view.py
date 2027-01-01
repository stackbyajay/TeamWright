"""Check that the staffing view presents only offline planning information."""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import team_view as view


class TeamView(unittest.TestCase):
    def test_fixed_slots_and_review_wait(self):
        with patch('aura.providers.propose', side_effect=AssertionError('unexpected model call')):
            options = view.plans()['scenarios']
        self.assertEqual(list(options), [1, 2, 3])
        self.assertEqual(options[2], options[3])
        for case, scale in [('low', 1), ('high', 2)]:
            single, pair = options[1][case], options[2][case]
            self.assertEqual(single['elapsed_minutes'], 36 * scale)
            self.assertEqual(pair['elapsed_minutes'], 28 * scale)
            self.assertEqual(pair['peak_builders'], 2)
            self.assertEqual(single['effort_minutes'], pair['effort_minutes'])
            tasks = pair['schedule']
            self.assertEqual(tasks['a']['start'], tasks['b']['start'])
            self.assertEqual(tasks['a']['verified'], tasks['b']['review'])
            self.assertEqual(tasks['b']['verified'], tasks['c']['start'])
            self.assertEqual(tasks['c']['verified'], pair['integration_start'])

    def test_projection_has_no_source_or_grading_records(self):
        _, report = view.preview_project(view.PROJECT)
        report['private'] = 'fixture marker'
        report['recommendation']['compute']['extra'] = 'fixture marker'
        report['work']['a']['extra'] = 'fixture marker'
        with patch.object(view, 'preview_project', return_value=({'reference':'fixture marker'}, report)):
            data = view.plans()
        self.assertNotIn('fixture marker', str(data))
        data['goal'] = '<em>unsafe & untrusted</em>'
        page = view.render(data)
        self.assertIn('&lt;em&gt;unsafe &amp; untrusted&lt;/em&gt;', page)
        self.assertNotIn('<em>', page)
        self.assertNotIn('src=', page)
        self.assertNotIn('<script', page)
        self.assertNotRegex(page, r'https?://')
        self.assertNotIn('scope_id', page)

    def test_reject_drift_and_infeasible_plans(self):
        frozen = view.preview_project(view.PROJECT)
        report = frozen[1]
        with patch.object(view, 'preview_project', return_value=frozen):
            report['staffing']['verifiers'] = 2
            with self.assertRaisesRegex(ValueError, 'telemetry team'):
                view.plans()
            report['staffing']['verifiers'] = 1
            report['recommendation']['blockers'] = ['Revise.']
            with self.assertRaises(ValueError):
                view.plans()
            report['recommendation']['blockers'].clear()
            report['recommendation']['options'][2]['low'] += 1
            with self.assertRaises(ValueError):
                view.plans()

    def test_cli_from_unrelated_folder_generates_all_six_schedules(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        output = root/'team plan.html'
        subprocess.run([sys.executable,'-I','-B',view.__file__,output], cwd=root, check=True)
        page = output.read_text(encoding='utf-8')
        self.assertEqual(page, view.render(view.plans()))
        self.assertIn('Two additional reviewers are planned', page)
        self.assertIn('One independent verifier', page)
        self.assertEqual(page.count('class="chart slots-'), 6)
        self.assertEqual(page.count('type="radio"'), 5)
        for value in ('All times are planning estimates', 'No live engineering verdict',
                      '28–56 min', '3,072 output tokens', 'Wait for slot',
                      'Wait for A and B', 'Queue 16–20', 'Combined check 48–56'):
            self.assertIn(value, page)
