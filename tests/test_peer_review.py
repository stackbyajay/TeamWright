"""Exercise required peer reviews on the ordinary, persistent PCM queue."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from aura import dialogue, manager, peer_review
from aura.audit import audit
from aura.engineering import ROOT, verify
from aura.queue import Queue, handle


class PeerReview(TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory()))
        self.project = copytree(ROOT/'examples/pcm', base/'project')
        self.run_dir = base/'run'
        self.q = Queue(self.run_dir/'run.db')

    def start(self, owners=('alice',), *, required=True):
        self.owners = owners
        path = self.project/'scope.json'
        scope = dialogue.read(path)
        review = scope['review'] = dict(owners=list(owners))
        if required:
            review['required'] = True
        if len(owners) == 2:
            review['risks'] = ['scoring']
        path.write_text(json.dumps(scope))
        dialogue.begin(self.run_dir, self.project)
        dialogue.respond(self.run_dir, 'yes', fixture=True, attempt_limit=2)

    def submit(self, name='size', source=None):
        state = self.q.snapshot()
        module, = state['plan']['jobs'][name]['files']
        if source is None:
            source = (ROOT/'evidence/pcm/candidate'/module).read_text()
        ticket = state['tasks'][name]['ticket']
        proposal = dict(ticket=ticket, files={module: source})
        return self.q.submit(name, proposal)

    def approve(self, name, key):
        for owner in self.owners:
            self.q.peer_review(name, owner, key, 'APPROVE', 'Reviewed the units and boundary conditions.')

    def verified_components(self):
        for name in ('size', 'period'):
            key = self.submit(name)
            self.approve(name, key)
            self.assertEqual(self.q.check(name, 'quality', key)['status'], 'PASS')
        return peer_review.integration_handle(self.q.snapshot())

    def test_review_policy_requires_an_explicit_boolean(self):
        path = self.project/'scope.json'
        scope = dialogue.read(path)
        for value in ('false', 1, None):
            scope['review'] = dict(owners=['alice'], required=value)
            path.write_text(json.dumps(scope))
            with self.subTest(required=value), self.assertRaises(ValueError):
                dialogue.begin(self.run_dir, self.project)
        self.assertFalse(self.q.path.exists())

    def test_advisory_panel_preserves_old_verification(self):
        self.start(required=False)
        key = self.submit()
        with self.assertRaises(ValueError):
            self.approve('size', key)
        self.assertEqual(self.q.check('size', 'quality', key)['status'], 'PASS')

    def test_wrong_actor_stale_handle_and_invalid_decision_leave_no_vote(self):
        self.start()
        key = self.submit()
        before = self.q.snapshot()
        for actor, token, decision, note in (
            ('engineer-size', key, 'APPROVE', 'Self review'),
            ('quality', key, 'APPROVE', 'Same verifier'),
            ('outsider', key, 'APPROVE', 'Wrong owner'),
            ('alice', 'wrong', 'APPROVE', 'Outdated'),
            ('alice', key, 'MAYBE', 'Invalid decision'),
            ('alice', key, 'APPROVE', '  '),
            ('alice', key, 'REQUEST_CHANGES', '  '),
        ):
            with self.subTest(actor=actor, decision=decision), self.assertRaises(ValueError):
                self.q.peer_review('size', actor, token, decision, note)
        self.assertEqual(self.q.snapshot(), before)

    def test_owner_cannot_pick_up_even_another_task_or_verify(self):
        self.start()
        task = self.q.snapshot()['tasks']['period']
        for worker in ('alice', 'ALICE'):
            with self.subTest(worker=worker), self.assertRaises(ValueError):
                self.q.pickup('period', task['builder'], task['ticket'], worker)
        key = self.submit()
        self.approve('size', key)
        with self.assertRaises(ValueError):
            self.q.check('size', 'alice', key)
        self.assertEqual(self.q.snapshot()['tasks']['size']['state'], 'SUBMITTED')

    def test_every_owner_required_for_exact_candidate_after_restart(self):
        self.start(('alice', 'bob'))
        key, other = self.submit(), self.submit('period')
        self.assertEqual(handle(self.q.snapshot(), 'size'), key)
        with patch('aura.queue.verify') as execute:
            with self.assertRaises(ValueError):
                self.q.check('size', 'quality', key)
            self.q.peer_review('size', 'bob', key, 'APPROVE', 'Trace checked')
            self.q = Queue(self.q.path)
            with self.assertRaises(ValueError):
                self.q.check('size', 'quality', key)
            self.q.peer_review('size', 'alice', key, 'APPROVE', 'Code checked')
            with self.assertRaises(ValueError):
                self.q.check('period', 'quality', other)
            execute.assert_not_called()
        self.assertEqual(self.q.check('size', 'quality', key)['status'], 'PASS')
        self.assertEqual(self.q.snapshot()['tasks']['period']['state'], 'SUBMITTED')

    def test_concurrent_duplicate_approval_and_conflict(self):
        self.start(('alice', 'bob'))
        key = self.submit()
        barrier = Barrier(4)
        args = ('size', 'alice', key, 'APPROVE', 'PCM padding checked')

        def vote(_):
            barrier.wait(timeout=10)
            Queue(self.q.path).peer_review(*args)

        before = self.q.snapshot()
        with ThreadPoolExecutor(4) as pool:
            list(pool.map(vote, range(4)))
        once = self.q.snapshot()
        self.assertNotEqual(once, before)
        votes = [e for e in once['events'] if e['action'] == 'PEER_REVIEW']
        self.assertEqual([(e['reviewer'], e['handle']) for e in votes], [('alice', key)])
        self.q.peer_review(*args)
        with self.assertRaises(ValueError):
            self.q.peer_review('size', 'alice', key, 'REQUEST_CHANGES', 'Changed my mind')
        with self.assertRaises(ValueError):
            self.q.check('size', 'quality', key)
        self.assertEqual(self.q.snapshot(), once)

    def test_rejection_returns_feedback_without_execution_and_consumes_attempt(self):
        self.start(('alice', 'bob'))
        first = self.submit()
        reason = 'Clarify packed versus padded samples'
        with patch('aura.queue.verify') as execute:
            self.q.peer_review('size', 'alice', first, 'APPROVE', 'Reviewed')
            self.q.peer_review('size', 'bob', first, 'REQUEST_CHANGES', reason)
            task = self.q.snapshot()['tasks']['size']
            self.assertEqual(task['state'], 'QUEUED')
            self.assertEqual(task['history'][0]['execution'], 'NOT_TESTED')
            self.assertEqual(task['history'][0]['status'], 'CHANGES_REQUESTED')
            self.assertEqual(task['history'][0]['reviewer'], 'bob')
            self.assertEqual(task['history'][0]['reason'], reason)
            with self.assertRaises(ValueError):
                self.q.check('size', 'quality', first)
            manager.dispatch(self.run_dir)
            self.assertIn(reason, dialogue.read(self.run_dir/'outbox/size-2.json')['brief'])
            second = self.submit()  # Identical source bytes, different attempt.
            self.assertNotEqual(first, second)
            with self.assertRaises(ValueError):
                self.q.peer_review('size', 'alice', first, 'APPROVE', 'Reviewed')
            self.q.peer_review('size', 'bob', second, 'APPROVE', 'New attempt')
            with self.assertRaises(ValueError):
                self.q.check('size', 'quality', second)
            self.q.peer_review('size', 'alice', second, 'REQUEST_CHANGES', 'Still missing')
            execute.assert_not_called()
        task = self.q.snapshot()['tasks']['size']
        self.assertEqual((task['state'], task['attempt']), ('BLOCKED', 2))

    def test_peer_approval_cannot_override_failed_tests(self):
        self.start()
        first = self.submit(source='def payload_bytes(frames, channels, sample_format): return 0')
        self.approve('size', first)
        self.assertEqual(self.q.check('size', 'quality', first)['status'], 'FAIL')
        manager.dispatch(self.run_dir)
        second = self.submit()
        with self.assertRaises(ValueError):
            self.q.check('size', 'quality', second)
        self.approve('size', second)
        self.assertEqual(self.q.check('size', 'quality', second)['status'], 'PASS')

    def test_cancellation_stops_outstanding_approvals(self):
        self.start(('alice', 'bob'))
        key = self.submit()
        self.q.peer_review('size', 'alice', key, 'APPROVE', 'Checked byte units')
        self.q.cancel()
        restarted = Queue(self.q.path)
        before = restarted.snapshot()
        self.assertEqual(before['state'], 'CANCELLED')
        with self.assertRaises(ValueError):
            restarted.peer_review('size', 'bob', key, 'APPROVE', 'Late approval')
        with self.assertRaises(ValueError):
            restarted.check('size', 'quality', key)
        self.assertEqual(restarted.snapshot(), before)

    def test_cancel_during_check_discards_late_verifier_result(self):
        self.start()
        key = self.submit()
        self.approve('size', key)

        def late(*args, **kwargs):
            Queue(self.q.path).cancel()
            return dict(status='PASS')

        with patch('aura.queue.verify', side_effect=late), self.assertRaises(ValueError):
            self.q.check('size', 'quality', key)
        state = self.q.snapshot()
        self.assertEqual(state['state'], 'CANCELLED')
        self.assertFalse(state['tasks']['size']['history'])
        self.assertFalse(any(e['action'] == 'CHECKED' for e in state['events']))

    def test_peer_can_reject_while_verifier_checks_other_component(self):
        self.start()
        size = self.submit()
        period = self.submit('period', 'def elapsed_periods(*args): return 0')
        self.approve('size', size)

        def overlap(*args, **kwargs):
            Queue(self.q.path).peer_review('period', 'alice', period, 'REQUEST_CHANGES',
                                            'Check progress across a period boundary')
            return verify(*args, **kwargs)

        with patch('aura.queue.verify', side_effect=overlap):
            self.assertEqual(self.q.check('size', 'quality', size)['status'], 'PASS')
        manager.dispatch(self.run_dir)
        new = self.submit('period')
        self.approve('period', new)
        self.assertEqual(self.q.check('period', 'quality', new)['status'], 'PASS')
        self.approve(None, peer_review.integration_handle(self.q.snapshot()))
        self.assertEqual(self.q.join('quality')['status'], 'PASS')
        manager.export(self.run_dir)
        summary = audit(self.project, self.run_dir)
        self.assertEqual((summary['peer_reviews'], summary['peer_rejections']), (4, 1))

    def test_verifier_interruption_reuses_only_the_original_review(self):
        self.start()
        key = self.submit()
        self.approve('size', key)
        with patch('aura.queue.verify', side_effect=RuntimeError('interrupted verifier')):
            with self.assertRaisesRegex(RuntimeError, 'interrupted verifier'):
                self.q.check('size', 'quality', key)
        expiry = self.q.snapshot()['tasks']['size']['until']
        restarted = Queue(self.q.path, clock=lambda: expiry + 1)
        resumed = restarted.snapshot()
        self.assertEqual(resumed['tasks']['size']['state'], 'SUBMITTED')
        self.assertEqual(handle(resumed, 'size'), key)
        self.assertEqual(restarted.check('size', 'quality', key)['status'], 'PASS')
        saved = restarted.snapshot()
        self.assertEqual(saved['tasks']['size']['attempt'], 1)
        self.assertEqual(sum(e['action'] == 'PEER_REVIEW' for e in saved['events']), 1)

    def test_integration_needs_its_own_approvals_and_remains_human_review(self):
        self.start(('alice', 'bob'))
        with self.assertRaises(ValueError):
            peer_review.integration_handle(self.q.snapshot())
        key = self.verified_components()
        with patch('aura.queue.integrate') as execute:
            with self.assertRaises(ValueError):
                self.q.join('quality')
            with self.assertRaises(ValueError):
                self.approve(None, handle(self.q.snapshot(), 'period'))
            self.q.peer_review(None, 'bob', key, 'APPROVE', 'Combined trace checked')
            with self.assertRaises(ValueError):
                self.q.join('quality')
            self.q.peer_review(None, 'alice', key, 'APPROVE', 'Combined source checked')
            with self.assertRaises(ValueError):
                self.q.join('alice')
            execute.assert_not_called()
        self.assertEqual(Queue(self.q.path).join('quality')['status'], 'PASS')
        self.assertEqual(self.q.snapshot()['state'], 'READY_FOR_REVIEW')
        manager.export(self.run_dir)
        self.assertEqual(audit(self.project, self.run_dir, rerun=True)['rerun'], 'PASS')

    def test_integration_rejection_cannot_join_or_export(self):
        self.start()
        key = self.verified_components()
        self.q.peer_review(None, 'alice', key, 'REQUEST_CHANGES', 'Clarify units across modules')
        restarted = Queue(self.q.path)
        with self.assertRaises(ValueError):
            restarted.join('quality')
        with self.assertRaises(ValueError):
            manager.export(self.run_dir)
        self.assertFalse((self.run_dir/'candidate').exists())

    def test_rework_replays_and_altered_or_missing_reviews_fail_audit(self):
        self.start()
        old = self.submit(source='def payload_bytes(*args): return 0')
        self.q.peer_review('size', 'alice', old, 'REQUEST_CHANGES', 'Handle sample padding')
        manager.dispatch(self.run_dir)
        key = self.verified_components()
        self.approve(None, key)
        self.q.join('quality')
        manager.export(self.run_dir)
        self.assertEqual(audit(self.project, self.run_dir)['consistency'], 'PASS')
        path = self.run_dir/'evidence.json'
        evidence = dialogue.read(path)
        rows = evidence['events']
        votes = [i for i, event in enumerate(rows) if event['action'] == 'PEER_REVIEW']
        self.assertEqual(len(votes), 4)
        rejection, size, period, combined = votes
        self.assertNotIn('task', rows[combined])
        self.assertEqual(rows[combined]['handle'], key)
        for label, pos, replacement in (
            ('dropped approval', size, []),
            ('duplicate approval', size, [rows[size], rows[size]]),
            ('wrong attempt', size, [dict(rows[size], handle=old)]),
            ('changed note', period, [dict(rows[period], note='Rewritten')]),
            ('changed decision', rejection, [dict(rows[rejection], decision='APPROVE')]),
            ('self approval', size, [dict(rows[size], reviewer='engineer-size')]),
            ('dropped integrated review', combined, []),
            ('wrong integrated receipt', combined, [dict(rows[combined], review_id='0'*64)]),
        ):
            with self.subTest(change=label):
                altered = deepcopy(evidence)
                altered['events'][pos:pos+1] = replacement
                path.write_text(json.dumps(altered))
                with self.assertRaises(ValueError):
                    audit(self.project, self.run_dir)
