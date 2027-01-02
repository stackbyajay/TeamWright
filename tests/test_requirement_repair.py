"""The brief can change the correct file even when the visible output is identical."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import engineering, requirement_repair as repair


def independent(wanted=0):
    test = ('import unittest\nfrom feed import feed\nfrom strips import strips\n'
            'class Boundary(unittest.TestCase):\n'
            '    def test_count(self):\n'
            '        self.assertEqual(feed(78, 2), 80)\n'
            f'        self.assertEqual(strips(80), {wanted})\n')
    return dict(tests={'test_factory.py': test}, inventory=('test_factory.Boundary.test_count',),
                reviewer='factory-review')


class RequirementRepair(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name) / 'session'
        sample = Path(__file__).resolve().parents[1] / 'examples/counter20/roll.json'
        self.job = json.loads(sample.read_text())

    def test_identical_display_different_contract(self):
        total = repair.run(self.home, **self.job)
        self.assertEqual((total['output_matches'], total['survivors']), (4, 2))
        self.assertEqual(total['equivalence'], dict(period=40, increment=0, checked=40))
        self.assertEqual(total['target'], 'strips.py')
        self.job['requirement'] = self.job['requirement'].replace(
            'store the cumulative pulse count', 'keep the pulse count within the current roll')
        local = repair.run(self.home.with_name('local'), **self.job)
        self.assertEqual(local['target'], 'feed.py')
        for result in [total, local]:
            self.assertEqual(result['status'], 'AWAITING_REVIEW')
            self.assertEqual(result['attempts'], 1)
            self.assertEqual([f for f in self.job['files'] if result['files'][f] != self.job['files'][f]],
                             [result['target']])
        self.assertEqual(total['inferred_trace'][5], [40, 0, 8])
        self.assertEqual(local['inferred_trace'][5], [0, 0, 8])

    def test_tie_needs_proof(self):
        with patch.object(repair.expression_equivalence, 'prove', return_value=None):
            result = repair.run(self.home, **self.job)
        self.assertEqual((result['status'], result['attempts']), ('UNPROVEN_EQUIVALENCE', 0))

    def test_silent_reset_even_when_output_is_right(self):
        self.job['files']['feed.py'] = 'def feed(s, e): return (s + e) % 40'
        result = repair.run(self.home, **self.job)
        self.assertEqual(result['status'], 'SILENT_VIOLATION')
        self.assertEqual(result['original_violation']['reason'], 'STATE')
        self.assertEqual(result['attempts'], 0)

    def test_new_probe_exposes_bug_outside_visible_examples(self):
        self.job['files']['feed.py'] = 'def feed(s, e): return (s + e) % 80'
        # Isolate the late reset from the starter's earlier strip error.
        self.job['files']['strips.py'] = 'def strips(x): return (x % 40) // 5'
        self.job['cases'] = [[0, [0, 1, 4], [8, 8, 12]]]
        result = repair.run(self.home, **self.job)
        self.assertEqual(result['status'], 'SILENT_VIOLATION')
        self.assertEqual(result['original_violation']['previous'], 79)

    def test_incomplete_or_contradictory_requirement_does_not_trigger_work(self):
        for brief in ('Report the current position.', self.job['requirement'] + ' A roll is 80 pulses.'):
            with patch.object(engineering, 'run_suite') as runner:
                result = repair.run(self.home, **{**self.job, 'requirement': brief})
                self.assertEqual(result['status'], 'UNCLEAR_REQUIREMENT')
                runner.assert_not_called()

    def test_review_holds_on_failure_and_cannot_change_test(self):
        repair.run(self.home, **self.job)
        veto = repair.review(self.home, self.job, **independent(1))
        self.assertEqual(veto['status'], 'HOLD')
        self.assertEqual(veto['files'], self.job['files'])
        with self.assertRaisesRegex(ValueError, 'changed review'):
            repair.review(self.home, self.job, **independent())

    def test_success_replay_and_changed_requirement(self):
        start = repair.run(self.home, **self.job)
        verified = repair.review(self.home, self.job, **independent())
        self.assertEqual(verified['source'], start['candidate'])
        self.assertEqual(verified['status'], 'AWAITING_HUMAN_REVIEW')
        with patch.object(engineering, 'run_suite') as runner:
            self.assertEqual(repair.run(self.home, **self.job), start)
            self.assertEqual(repair.review(self.home, self.job, **independent()), verified)
            self.job['requirement'] += ' '
            with self.assertRaises(ValueError):
                repair.run(self.home, **self.job)
            runner.assert_not_called()

    def test_interrupted_attempt_does_not_repeat(self):
        original = engineering.run_suite
        def stop(files, *args, **kwargs):
            if files != self.job['files']:
                raise KeyboardInterrupt
            return original(files, *args, **kwargs)
        with patch.object(engineering, 'run_suite', side_effect=stop), self.assertRaises(KeyboardInterrupt):
            repair.run(self.home, **self.job)
        with patch.object(engineering, 'run_suite') as runner:
            result = repair.run(self.home, **self.job)
            self.assertEqual((result['status'], result['outcome'], result['attempts']),
                             ('HOLD', 'INTERRUPTED', 1))
            self.assertEqual(result['files'], self.job['files'])
            runner.assert_not_called()
