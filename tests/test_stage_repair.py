"""Regression cases for bounded diagnosis, escalation, recovery and independent veto."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import engineering as eng, stage_repair as stage
from aura.stage_review import review


def project():
    files = {'sequence.py': 'def sequence(x): return x + 1\n',
             'offset.py': 'def offset(frame):\n    return frame - 4  # four bytes per frame\n',
             'lane.py': 'def lane(x): return x % 7\n'}
    return dict(name='playback', requirement='Find the next frame, byte offset and bus lane.',
                stages=('sequence', 'offset', 'lane'), files=files,
                cases=tuple((x, x + 1, (x + 1) * 4, (x + 1) * 4 % 7) for x in (0, 1, 2, 10)))


def independent(wanted=128):
    code = ('import unittest\nfrom offset import offset\n'
            'class Edge(unittest.TestCase):\n'
            f'    def test_large(self): self.assertEqual(offset(32), {wanted})\n')
    return dict(tests={'test_other.py': code}, inventory=('test_other.Edge.test_large',),
                reviewer='independent')


class StageTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name) / 'audit'
        self.job = project()

    def run_job(self):
        return stage.run(self.home, **self.job)

    def test_forecast_committed_before_first_execution(self):
        original = eng.run_suite
        def observe(*args, **kwargs):
            saved = json.loads((self.home / 'prediction.json').read_text())
            self.assertEqual(saved['suspects'], ['offset.py'])
            self.assertEqual(saved['predictions'][0], dict(isolated=[1, -3, 4], chain=[1, -3, 4]))
            return original(*args, **kwargs)
        with patch.object(eng, 'run_suite', side_effect=observe) as runner:
            result = self.run_job()
        self.assertEqual((runner.call_count, result['attempts']), (4, 1))
        self.assertEqual(result['status'], 'AWAITING_REVIEW')
        self.assertEqual(result['witness'], dict(row=0, input=1, observed=-3, expected=4))
        original_files = self.job['files']
        self.assertEqual(result['files'], {**original_files, 'offset.py':
                         original_files['offset.py'].replace('frame - 4', 'frame * 4')})
        self.assertEqual(original_files, project()['files'])

    def test_wrong_value_with_correct_failed_ids_cannot_trigger_search(self):
        bad = stage._forecast(self.job['stages'], self.job['files'], self.job['cases'])
        bad[0]['isolated'][1] = -2
        with patch.object(stage, '_forecast', return_value=bad), patch.object(stage, '_search') as search:
            result = self.run_job()
        search.assert_not_called()
        self.assertEqual(result['status'], 'PREDICTION_MISMATCH')
        self.assertEqual(result['attempts'], 0)

    def test_downstream_symptom_is_not_the_cause(self):
        state = self.run_job()
        self.assertTrue(any('chain_1_2' in case for case in state['failed']))
        self.assertFalse(any('isolated_1_2' in case for case in state['failed']))
        self.assertEqual(state['target'], 'offset.py')

    def test_nonunique_edit_holds_before_submission(self):
        self.job['files']['offset.py'] = 'def offset(x): return x & 3'
        self.job['cases'] = ((3, 4, 7, 0), (7, 8, 11, 4))
        state = self.run_job()
        self.assertEqual((state['status'], state['attempts']), ('AMBIGUOUS_EDIT', 0))
        self.assertGreaterEqual(state['matches'], 2)

    def test_multiple_broken_stages_do_not_authorize_any_patch(self):
        self.job['files']['sequence.py'] = 'def sequence(x): return x - 1'
        state = self.run_job()
        self.assertEqual((state['status'], state['attempts']), ('AMBIGUOUS_STAGE', 0))
        self.assertEqual(state['files'], self.job['files'])

    def test_no_final_failure_cannot_authorize_a_change(self):
        self.job['cases'] = self.job['cases'][:1]
        self.assertEqual(self.run_job()['status'], 'NO_FINAL_WITNESS')
        self.assertFalse(self.home.exists())

    def test_unsupported_syntax_and_excessive_shifts_never_run(self):
        with patch.object(eng, 'run_suite') as runner:
            for source in ('# coding: utf-16\ndef offset(x): return x',
                           'def offset(__debug__): return __debug__',
                           'def offset(x): return x << 999999',
                           'def offset(x): return abs(x)',
                           'def offset(x): return True',
                           'def offset(x): return x // 0',
                           'def offset(x=0): return x',
                           'def offset(x): return x\nprint(1)'):
                self.job['files']['offset.py'] = source
                self.assertEqual(self.run_job()['status'], 'UNSUPPORTED')
            runner.assert_not_called()

    def test_invalid_examples_rejected(self):
        self.job['cases'] = ((False, 1, 4, 4),)
        with self.assertRaisesRegex(ValueError, 'bounded integer'):
            self.run_job()
        for rows in [(), ((1, 2, 8),), ((0, 1, 4, 4), (0, 1, 4, 4))]:
            self.job['cases'] = rows
            with self.assertRaisesRegex(ValueError, 'public cases'):
                self.run_job()

    def test_physical_lines_are_preserved(self):
        self.job['files']['offset.py'] = '# notes\f retained\r\ndef offset(x): return x - 4\r\n'
        result = self.run_job()
        self.assertEqual(result['files']['offset.py'], '# notes\f retained\r\ndef offset(x): return x * 4\r\n')

    def test_review_cannot_accept_an_uninformative_check(self):
        public = self.run_job()
        weak = independent()
        weak['tests']['test_other.py'] = weak['tests']['test_other.py'].replace(
            'self.assertEqual(offset(32), 128)', 'self.assertIs(type(offset(32)), int)')
        state = review(self.home, self.job, **weak)
        self.assertEqual(state, dict(status='HOLD', source=public['source'], files=self.job['files']))

    def test_restart_does_not_submit_again(self):
        result = self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            self.assertEqual(self.run_job(), result)
            runner.assert_not_called()

    def test_early_exit_cannot_hide_spent_history(self):
        self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            self.job['cases'] = self.job['cases'][:1]
            with self.assertRaisesRegex(ValueError, 'changed project'):
                self.run_job()
            self.job['files']['offset.py'] = 'def offset(x): return abs(x)'
            with self.assertRaisesRegex(ValueError, 'changed'):
                self.run_job()
            runner.assert_not_called()

    def test_changed_prediction_or_missing_journal_stops_recovery(self):
        self.run_job()
        path = self.home / 'prediction.json'
        saved = path.read_bytes()
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'changed prediction'):
            self.run_job()
        path.write_bytes(saved)
        (self.home / 'journal' / 'repair.sqlite3').rename(self.home / 'quarantined')
        with patch.object(eng, 'run_suite') as runner:
            with self.assertRaisesRegex(ValueError, 'incomplete journal'):
                self.run_job()
            runner.assert_not_called()

    def test_interruption_after_reservation_keeps_slot_spent(self):
        original = eng.run_suite
        def cut(files, *args, **kwargs):
            if files != self.job['files']:
                raise KeyboardInterrupt
            return original(files, *args, **kwargs)
        with patch.object(eng, 'run_suite', side_effect=cut), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            result = self.run_job()
            self.assertEqual((result['status'], result['outcome'], result['attempts']),
                             ('HOLD', 'INTERRUPTED', 1))
            self.assertEqual(result['files'], self.job['files'])
            self.assertEqual(self.run_job(), result)
            runner.assert_not_called()

    def test_integration_regression_is_vetoed(self):
        with patch.object(stage, '_search', return_value=(1, [({}, 'def offset(x): return 8')])):
            state = self.run_job()
        self.assertEqual(state['status'], 'HOLD')
        self.assertEqual(state['outcome'], 'REGRESSION')
        self.assertEqual(state['files'], self.job['files'])

    def test_review_never_submits_a_pending_repair(self):
        with patch.object(stage, '_search', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            result = review(self.home, self.job, **independent())
            runner.assert_not_called()
        self.assertEqual(result['status'], 'HOLD')

    def test_verified_candidate_still_requires_human_review(self):
        public = self.run_job()
        state = review(self.home, self.job, **independent())
        self.assertEqual(state['status'], 'AWAITING_HUMAN_REVIEW')
        self.assertEqual(state['source'], public['candidate'])
        self.assertEqual(state['files'], public['files'])

    def test_private_rejection_returns_original_without_feedback(self):
        public = self.run_job()
        for wrong in (129, 28):
            state = review(self.home, self.job, **independent(wrong))
            self.assertEqual(state, dict(status='HOLD', source=public['source'], files=self.job['files']))
        self.assertEqual(self.run_job(), public)

    def test_review_rejects_stale_source_and_self_review(self):
        self.run_job()
        for identity in ('integer-repair', 'PUBLIC-RUNNER'):
            with self.assertRaisesRegex(ValueError, 'independent'):
                review(self.home, self.job, **{**independent(), 'reviewer': identity})
        self.job['files']['offset.py'] += '# changed'
        with self.assertRaisesRegex(ValueError, 'changed plan'):
            review(self.home, self.job, **independent())
