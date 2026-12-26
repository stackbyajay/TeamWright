"""Exercise the agreement gate with a fresh CLI process for every turn."""
import json
from pathlib import Path
from shutil import copytree
import subprocess
import sys
import tempfile
import unittest

from aura.engineering import ROOT
from aura.queue import Queue


class Dialogue(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run_dir = Path(tmp.name)/'run'
        self.project = copytree(ROOT/'examples/capture_recovery', Path(tmp.name)/'project')
        self.scope = json.loads((self.project/'scope.json').read_text())
        self.db = self.run_dir/'run.db'
        self.requirements = self.run_dir/'requirements.json'

    def cli(self, command, *args, refused=False):
        result = subprocess.run([sys.executable, '-B', '-m', 'aura', command, self.run_dir, *args],
                                cwd=ROOT, capture_output=True, text=True, timeout=20)
        self.assertNotIn('Traceback', result.stderr)
        if refused:
            self.assertGreater(result.returncode, 0, result.stdout)
            return
        self.assertEqual(result.returncode, 0, result.stderr or result.stdout)
        return json.loads(result.stdout)

    def assert_waiting(self):
        self.assertFalse(self.db.exists())
        self.assertFalse(self.requirements.exists())
        self.assertEqual(list((self.run_dir/'outbox').glob('*.json')), [])

    def turn(self, status, *args):
        response = self.cli(*args)
        self.assertEqual(response['status'], status)
        self.assert_waiting()
        return response

    def present(self):
        response = self.turn('AWAITING_CONFIRMATION', 'new', self.project, '--answer', 'max_gap=2')
        self.assertEqual(response['restatement'], self.scope['outcome'])
        self.assertEqual(response['answers'], {'max_gap': '2'})
        return response

    def test_question_requires_answer_then_confirmation(self):
        response = self.turn('NEEDS_INPUT', 'new', self.project)
        self.assertEqual(response['questions']['max_gap']['ask'], self.scope['questions']['max_gap']['ask'])
        self.cli('reply', 'yes', refused=True)
        self.assert_waiting()
        revised = 'Conceal at most one consecutive missing packet.'
        response = self.turn('AWAITING_CONFIRMATION', 'revise', revised, '--answer', 'max_gap=1')
        self.assertEqual(response['questions'], {})
        self.cli('reply', 'yes')
        scope = Queue(self.db).snapshot()['plan']['scope']
        self.assertEqual(scope['answers'], {'max_gap': '1'})
        self.assertEqual(scope['approval'], 'explicit')

    def test_partial_answers_do_not_remove_unrelated_questions(self):
        self.scope['questions']['format'] = {'ask': 'Which file extension should be used?'}
        (self.project/'scope.json').write_text(json.dumps(self.scope))
        self.turn('NEEDS_INPUT', 'new', self.project)
        response = self.turn('NEEDS_INPUT', 'revise', 'Use a WAV container.', '--answer', 'format=wav')
        self.assertEqual(list(response['questions']), ['max_gap'])
        response = self.turn('AWAITING_CONFIRMATION', 'revise', 'Use WAV and stop on any packet loss.',
                             '--answer', 'max_gap=0')
        self.assertEqual(response['answers'], {'max_gap': '0', 'format': 'wav'})

    def test_no_requires_another_presentation(self):
        self.present()
        self.cli('dispatch', refused=True)
        self.assert_waiting()
        reply = self.turn('NEEDS_REVISION', 'reply', 'no')
        self.assertEqual(self.cli('status'), reply)
        self.cli('reply', 'yes', refused=True)
        self.assert_waiting()

    def test_qualified_yes_and_free_text_are_feedback(self):
        self.present()
        for feedback in ('yes, but stop at one lost packet', 'Please clarify the WAV format.', 'yesterday'):
            with self.subTest(feedback=feedback):
                self.turn('NEEDS_REVISION', 'reply', feedback)
                self.cli('reply', 'yes', refused=True)
                self.assert_waiting()
                self.turn('AWAITING_CONFIRMATION', 'revise', 'Restore the capture with at most one loss.',
                          '--answer', 'max_gap=1')

    def test_restatement_reaches_locked_requirements_and_engineer(self):
        self.present()
        self.turn('NEEDS_REVISION', 'reply', 'Stop on the first missing packet and use one engineer.')
        revised = 'Recover observed samples and stop on any loss. Assign one engineer at a time.'
        response = self.turn('AWAITING_CONFIRMATION', 'revise', revised,
                             '--answer', 'max_gap=0', '--cap', '1', '--budget', '30')
        self.assertIn(revised, response.values())
        self.cli('reply', 'yes')
        locked = self.requirements.read_bytes()
        queue = Queue(self.db)
        snapshot = queue.snapshot()
        scope = snapshot['plan']['scope']
        self.assertEqual(json.loads(locked), scope)
        self.assertIn(revised, scope.values())
        self.assertEqual(scope['answers'], {'max_gap': '0'})
        self.assertEqual(scope['budget_minutes'], 30)
        self.assertEqual(snapshot['cap'], 1)
        self.cli('dispatch')
        packets = list((self.run_dir/'outbox').glob('*.json'))
        self.assertEqual(len(packets), 1)
        self.assertIn(revised, json.loads(packets[0].read_text())['brief'])
        for args in [('revise', 'Use a different format.'), ('reply', 'no'),
                     ('reply', 'yes'), ('new', self.project)]:
            with self.subTest(args=args):
                self.cli(*args, refused=True)
                self.assertEqual(self.requirements.read_bytes(), locked)
                self.assertEqual(queue.snapshot()['plan'], snapshot['plan'])

    def test_changed_project_invalidates_confirmation(self):
        shown = self.present()
        test = self.project/'private/test_integrated.py'
        test.write_text(test.read_text() + '\n# changed after presentation\n')
        self.cli('reply', 'yes', refused=True)
        self.assert_waiting()
        refreshed = self.turn('AWAITING_CONFIRMATION', 'status')
        self.assertNotEqual(shown['scope_id'], refreshed['scope_id'])
        self.cli('reply', 'yes')
        self.assertEqual(Queue(self.db).snapshot()['plan']['scope']['scope_id'], refreshed['scope_id'])

    def test_reworded_decision_needs_a_new_answer(self):
        self.present()
        question = 'How many missing packets may be concealed in the entire capture?'
        self.scope['questions']['max_gap']['ask'] = question
        (self.project/'scope.json').write_text(json.dumps(self.scope))
        self.cli('reply', 'yes', refused=True)
        pending = self.turn('NEEDS_INPUT', 'status')
        self.assertEqual(pending['questions']['max_gap']['ask'], question)
        self.assertNotIn('max_gap', pending['answers'])
        self.cli('reply', 'yes', refused=True)
        self.assert_waiting()
        updated = self.turn('AWAITING_CONFIRMATION', 'reply', '1')
        self.assertEqual(updated['answers'], {'max_gap': '1'})
        self.cli('reply', 'yes')
        self.assertEqual(Queue(self.db).snapshot()['plan']['scope']['answers'], {'max_gap': '1'})

    def test_removed_decision_does_not_block_a_fresh_confirmation(self):
        self.present()
        del self.scope['questions']['max_gap']
        (self.project/'scope.json').write_text(json.dumps(self.scope))
        self.cli('reply', 'yes', refused=True)
        refreshed = self.turn('AWAITING_CONFIRMATION', 'status')
        self.assertEqual(refreshed['answers'], {})
        self.assertEqual(refreshed['questions'], {})
        self.cli('reply', 'yes')
        self.assertEqual(Queue(self.db).snapshot()['plan']['scope']['answers'], {})
