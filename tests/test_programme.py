"""Check the programme manager against real local queues and frozen teaching inputs."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import dialogue
from aura.manager import dispatch
from aura.programme import programme
from aura.progress import progress
from aura.queue import Queue


PROJECT = Path(__file__).parent / 'fixtures/summary'


class Programme(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.run = self.folder / 'run'
        self.queue = Queue(self.run / 'run.db')

    def start(self, *, budget=None, project=PROJECT):
        dialogue.begin(self.run, project, budget=budget)
        dialogue.respond(self.run, 'yes', fixture=True)
        self.epoch = self.queue.snapshot()['events'][0]['at']

    def board(self, minutes=0, *, seconds=0):
        state = self.queue.snapshot()
        return programme(state, progress(self.run, state=state),
                         now=self.epoch + 60 * minutes + seconds)

    def submit(self, name):
        state = self.queue.snapshot()
        task = state['tasks'][name]
        file = next(iter(state['plan']['jobs'][name]['files']))
        files = {file: (PROJECT / 'reference' / file).read_text()}
        return self.queue.submit(name, dict(ticket=task['ticket'], files=files))

    def fail_build(self, name):
        task = self.queue.snapshot()['tasks'][name]
        self.queue.fail_build(name, task['builder'], task['ticket'], 'TIMEOUT')

    def test_observing_within_a_minute_is_stable_and_has_no_side_effects(self):
        self.start()
        state = self.queue.snapshot()
        report = progress(self.run, state=state)
        before = deepcopy((state, report))
        first = programme(state, report, now=self.epoch + 1)
        self.assertEqual(first, programme(state, report, now=self.epoch + 59))
        self.assertEqual((state, report), before)
        self.assertEqual(self.queue.snapshot(), state)
        self.assertEqual(first['timeline']['status'], 'NO_BUDGET')
        self.assertIsNone(first['timeline']['remaining_minutes'])
        self.assertEqual(first['teams']['chief']['tasks'], ['a', 'b', 'c'])
        self.assertEqual(first['teams']['engineering']['owners']['a'], 'engineer-a')
        self.assertFalse(first['replan_allowed'])
        self.assertNotIn('private', json.dumps(first))
        self.assertNotIn(state['tasks']['a']['ticket'], json.dumps(first))

    def test_accepted_deadline_tracks_high_milestones_and_slack_from_creation(self):
        self.start(budget=60)  # 56 high, first submissions at 16, four spare minutes
        current = self.board(17)['timeline']
        self.assertEqual(current['elapsed_minutes'], 17)
        self.assertEqual(current['remaining_minutes'], 43)
        self.assertEqual(current['delayed_tasks'], ['a', 'b'])
        self.assertEqual(current['status'], 'TRACKING')
        risk = self.board(21)
        self.assertEqual(risk['timeline']['status'], 'AT_RISK')
        self.assertEqual(risk['escalations'][-1]['owner'], 'programme')
        self.assertEqual(self.board(59, seconds=59)['timeline']['remaining_minutes'], 1)
        missed = self.board(60)
        self.assertEqual(missed['timeline']['status'], 'MISSED')
        self.assertEqual(self.board(90)['timeline']['remaining_minutes'], 0)
        self.assertFalse(missed['replan_allowed'])
        self.assertEqual(self.queue.snapshot()['state'], 'OPEN')

    def test_submission_switches_owner_and_milestone_to_quality(self):
        self.start(budget=56)
        self.submit('a')
        result = self.board(17)
        self.assertEqual(result['teams']['chief']['owners']['a'], 'quality')
        self.assertEqual(result['timeline']['delayed_tasks'], ['b'])
        self.assertEqual(self.board(21)['timeline']['delayed_tasks'], ['a', 'b'])

    def test_reviewer_rejection_does_not_publish_feedback_or_stop_healthy_sibling(self):
        self.start(budget=56)
        self.queue.request_changes('a', 'quality', self.submit('a'), 'confidential review')
        board = self.board()
        self.assertNotIn('confidential review', json.dumps(board))
        self.assertEqual(board['timeline']['status'], 'AT_RISK')
        self.assertEqual(board['teams']['chief']['owners']['b'], 'engineer-b')
        self.assertEqual(board['teams']['engineering']['blocked_by'], {'c': ['a']})
        self.assertEqual(board['escalations'][0]['reason'], 'CHANGES_REQUESTED')
        self.assertFalse(board['replan_allowed'])
        self.fail_build('b')
        closed = self.board(100)
        self.assertTrue(closed['replan_allowed'])
        self.assertEqual(closed['teams']['chief']['blocked_by'], {'c': ['a', 'b']})
        self.assertEqual(closed['timeline']['status'], 'BLOCKED')
        self.assertEqual(closed['timeline'], self.board(200)['timeline'])

    def test_cross_team_failure_rolls_up_to_common_lead(self):
        self.start(project=PROJECT.parent / 'delegation')
        self.fail_build('a')
        board = self.board()
        self.assertEqual(board['teams']['engineering-1']['blockers'], ['a'])
        self.assertEqual(board['teams']['engineering-2']['blocked_by'], {'c': ['a'], 'd': ['a']})
        self.assertEqual(board['teams']['engineering-3']['blocked_by'], {'e': ['a'], 'f': ['a']})
        self.assertEqual(board['teams']['chief']['blockers'], ['a', 'c', 'd', 'e', 'f'])
        self.assertEqual(board['escalations'][0]['route'], ['engineering-1', 'engineering', 'chief'])
        self.assertEqual(board['escalations'][0]['reason'], 'TIMEOUT')
        self.assertFalse(board['replan_allowed'])

    def test_expired_worker_rolls_up_even_when_no_budget_is_set(self):
        self.start()
        end = self.queue.snapshot()['tasks']['a']['until']
        Queue(self.run / 'run.db', clock=lambda: end).snapshot()
        result = self.board()
        self.assertIn('a', result['teams']['chief']['blockers'])
        self.assertEqual(result['escalations'][0]['reason'], 'EXPIRED')
        self.assertGreaterEqual(result['timeline']['elapsed_minutes'], 15)

    def test_integration_requires_separate_decision_when_every_task_passes(self):
        self.start(budget=56)
        for name in 'abc':
            dispatch(self.run)
            self.assertEqual(self.queue.check(name, 'quality', self.submit(name))['status'], 'PASS')
        board = self.board(49)
        self.assertEqual(board['timeline']['status'], 'AT_RISK')
        self.assertEqual(board['teams']['chief']['verified'], 3)
        self.assertFalse(board['replan_allowed'])

        def fail_join(*args):
            # Starting integration late cannot clear the existing schedule warning.
            self.assertEqual(self.board(50)['timeline']['status'], 'AT_RISK')
            return dict(status='FAIL', reason='integrated', candidate='test', log='internal trace')

        with patch('aura.queue.integrate', side_effect=fail_join):
            Queue(self.run / 'run.db', clock=lambda: self.epoch + 49 * 60).join('quality')
        blocked = self.board()
        self.assertTrue(blocked['replan_allowed'])
        self.assertEqual(blocked['escalations'][0]['owner'], 'quality')
        self.assertEqual(blocked['escalations'][0]['reason'], 'INTEGRATION_FAILED')
        self.assertEqual(blocked['escalations'][0]['suite'], 'integrated')
        self.assertNotIn('internal trace', json.dumps(blocked))

    def test_cancel_freezes_elapsed_clock_and_closes_alerts(self):
        self.start(budget=56)
        self.fail_build('a')
        self.queue.cancel()
        board = self.board(100)
        self.assertEqual(board['timeline']['status'], 'CANCELLED')
        self.assertEqual(board['timeline'], self.board(200)['timeline'])
        self.assertFalse(board['replan_allowed'])
        self.assertEqual(board['escalations'], [])
        self.assertEqual(board['teams']['chief']['blockers'], [])

    def test_stale_report_and_nonfinite_clock_are_rejected(self):
        self.start()
        stale = progress(self.run)
        self.fail_build('b')
        snapshot = self.queue.snapshot()
        with self.assertRaisesRegex(ValueError, 'matching'):
            programme(snapshot, stale)
        current = progress(self.run, state=snapshot)
        for invalid in (float('nan'), float('inf'), False):
            with self.subTest(now=invalid), self.assertRaisesRegex(ValueError, 'observation'):
                programme(snapshot, current, now=invalid)

    def test_terminal_deadline_uses_join_time_instead_of_the_later_status_read(self):
        self.start(budget=56)
        snapshot = self.queue.snapshot()
        # Pure reporting boundary test. No synthetic state is written to the queue.
        for task in snapshot['tasks'].values():
            task['state'] = 'VERIFIED'
        snapshot.update(state='READY_FOR_REVIEW', joins=1, integration={'status': 'PASS'})
        snapshot['events'].append(dict(action='JOINED', at=self.epoch + 56 * 60))
        for offset, status in ((0, 'ON_TIME'), (0.25, 'MISSED')):
            snapshot['events'][-1]['at'] = self.epoch + 56 * 60 + offset
            report = progress(self.run, state=snapshot)
            board = programme(snapshot, report, now=self.epoch + 7200)
            self.assertEqual(board['timeline']['status'], status)
            self.assertEqual(board['timeline']['elapsed_minutes'], 56)
            self.assertFalse(board['replan_allowed'])
        snapshot.update(state='BLOCKED')
        snapshot.pop('integration')
        snapshot['events'][-1]['action'] = 'JOIN_EXPIRED'
        board = programme(snapshot, progress(self.run, state=snapshot))
        self.assertEqual(board['escalations'][0]['reason'], 'INTEGRATION_EXPIRED')
        self.assertTrue(board['replan_allowed'])
