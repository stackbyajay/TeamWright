"""Owner-facing states for mandatory reviews, including dependent work."""
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
import unittest

from aura import dialogue, manager, recovery, retrospective
from aura.engineering import ROOT
from aura.queue import Queue
from aura.progress import progress
from aura.supervision import supervision


class PeerProgress(unittest.TestCase):
    def prepare(self, project='tests/fixtures/summary'):
        work = Path(self.enterContext(TemporaryDirectory()))
        self.run = work/'run'
        self.project = copytree(ROOT/project, work/'project')
        self.design = (self.project/'design.json').exists()
        self.path = self.project/('design.json' if self.design else 'scope.json')
        spec = dialogue.read(self.path)
        spec['review'] = dict(required=True, owners=['hardware', 'tests'], risks=['scoring'])
        self.path.write_text(json.dumps(spec))
        self.q = Queue(self.run/'run.db')
        return dialogue.begin(self.run, self.project)

    def submit(self, name):
        state = self.q.snapshot()
        filename, = state['plan']['jobs'][name]['files']
        source = (self.project/('reference' if self.design else 'candidate')/filename).read_text()
        return self.q.submit(name, dict(ticket=state['tasks'][name]['ticket'], files={filename: source}))

    def board(self):
        state = self.q.snapshot()
        return supervision(self.run, state, progress(self.run, state=state))

    def decide(self, task, owner, key, vote='APPROVE'):
        self.q.peer_review(task, owner, key, vote, 'Checked integer boundary behavior.')

    def test_status_moves_between_the_actual_owners(self):
        self.prepare('examples/pcm_progress')
        dialogue.respond(self.run, 'yes', fixture=True)
        key = self.submit('position')
        first = progress(self.run)
        self.assertEqual(first['next_owner'], 'hardware')
        self.assertEqual(first['tasks']['position']['wait_reason'], 'PEER_REVIEW')
        self.decide('position', 'tests', key)
        self.assertEqual(progress(self.run)['tasks']['position']['peer_review']['pending'], ['hardware'])
        self.decide('position', 'hardware', key)
        self.assertEqual(progress(self.run)['tasks']['position']['owner'], 'quality')

    def test_scope_change_requires_a_fresh_confirmation_and_cannot_downgrade(self):
        original = self.prepare('examples/pcm_progress')
        spec = dialogue.read(self.path)
        spec['review']['owners'][0] = 'audio'
        self.path.write_text(json.dumps(spec))
        refreshed = dialogue.respond(self.run, 'yes', fixture=True)
        self.assertIn('notice', refreshed)
        self.assertNotEqual(original['scope_id'], refreshed['scope_id'])
        dialogue.respond(self.run, 'yes', fixture=True)
        key = self.submit('position')
        spec['review']['required'] = False
        self.path.write_text(json.dumps(spec))
        with self.assertRaises(ValueError):
            self.decide('position', 'audio', key)
        with self.assertRaises(ValueError):
            self.q.check('position', 'quality', key)
        self.assertEqual(progress(self.run)['tasks']['position']['peer_review']['pending'], ['audio','tests'])

    def test_peer_rejection_is_a_blocked_review_not_a_lost_artifact(self):
        self.prepare()
        dialogue.respond(self.run, 'yes', fixture=True)
        key = self.submit('a')
        self.assertEqual(progress(self.run)['tasks']['a']['stage'], 'PEER_REVIEW')
        self.decide('a', 'hardware', key, 'REQUEST_CHANGES')
        board = self.board()
        self.assertFalse(board['evidence_gaps'])
        self.assertEqual(retrospective.report(self.run)['tasks']['a']['outcome'], 'FAILED')
        self.assertEqual(board['tasks']['a']['review'], 'CHANGES_REQUESTED')
        self.assertEqual(board['tasks']['a']['public'], 'NOT_TESTED')

    def test_dependent_jobs_and_integration_wait_for_every_owner(self):
        self.prepare()
        dialogue.respond(self.run, 'yes', fixture=True)
        self.assertEqual(progress(self.run)['tasks']['c']['wait_reason'], 'DEPENDENCY')
        for task in 'abc':
            manager.dispatch(self.run)
            key = self.submit(task)
            self.decide(task, 'hardware', key)
            self.decide(task, 'tests', key)
            if task == 'b':
                self.assertNotIn('c', progress(self.run)['dispatchable'])
            self.assertEqual(self.q.check(task, 'quality', key)['status'], 'PASS')
        view = progress(self.run)
        from aura.programme import programme
        state = self.q.snapshot()
        state['plan']['scope']['budget_minutes'] = 60
        start = state['events'][0]['at']
        late = programme(state, progress(self.run, state=state), now=start + 59*60)
        self.assertEqual(late['timeline']['status'], 'AT_RISK')
        key = view['integration_review']['handle']
        self.assertFalse(view['join_ready'])
        self.assertEqual(view['next_owner'], 'hardware')
        self.assertEqual(recovery.advice(self.q.snapshot(), self.board())['integration_gate'], 'WITHHELD')
        self.decide(None, 'hardware', key)
        self.assertEqual(progress(self.run)['next_owner'], 'tests')
        self.decide(None, 'tests', key, 'REQUEST_CHANGES')
        view = progress(self.run)
        self.assertEqual(view['state'], 'BLOCKED')
        self.assertEqual(view['next_owner'], 'chief')
        self.assertEqual(view['integration'], 'NOT_TESTED')
        board = self.board()
        self.assertEqual(board['next_owner'], 'chief')
        self.assertEqual(recovery.advice(self.q.snapshot(), board)['integration_gate'], 'WITHHELD')
        self.assertIn('CHANGES_REQUESTED', [item['reason'] for item in board['escalations']])
