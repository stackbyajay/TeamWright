"""Observe a real local queue with provider calls replaced by controlled responses."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import dialogue, worker
from aura.engineering import ROOT, digest, packet
from aura.manager import follow, overview
from aura.progress import progress
from aura.queue import Queue


PROJECT = ROOT / 'tests/fixtures/summary'


class Progress(unittest.TestCase):
    def setUp(self):
        self.run_dir = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'mission'
        dialogue.begin(self.run_dir, PROJECT)
        # Exercise the operator path under mocked provider transport only.
        dialogue.respond(self.run_dir, 'yes')
        self.queue = Queue(self.run_dir / 'run.db')

    def produce(self, name):
        state = self.queue.snapshot()
        module, = state['plan']['jobs'][name]['files']
        source = (PROJECT / 'reference' / module).read_text()
        reply = dict(model='offline', done=True,
                     message=dict(role='assistant', content=json.dumps({module: source})))
        dest = self.run_dir / 'proposals' / f'{name}-1.json'
        with patch('aura.providers._request', return_value=json.dumps(reply).encode()):
            worker.generate(self.queue, state, name, dict(kind='ollama', model='offline'), dest)
        return dest

    def test_pickup_cannot_imply_liveness_or_completion(self):
        status = progress(self.run_dir)
        self.assertEqual(status['tasks']['a']['stage'], 'AWAITING_PICKUP')
        self.assertEqual(status['tasks']['c']['stage'], 'DEPENDENCY')
        self.assertEqual(status['tasks']['c']['waiting_for'], ['a', 'b'])
        for name, label in [('a', 'provider-a'), ('b', 'manual-b')]:
            task = self.queue.snapshot()['tasks'][name]
            self.queue.pickup(name, task['builder'], task['ticket'], label, generated=name == 'a')
        report = progress(self.run_dir)
        self.assertEqual(report['tasks']['a']['stage'], 'PROVIDER_RESERVED')
        self.assertEqual(report['tasks']['b']['stage'], 'WORKER_RESERVED')
        self.assertEqual(report['inspections'], [])
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['progress']['verified'], 0)

    def test_operator_then_verifier(self):
        path = self.produce('a')
        before = self.queue.snapshot()
        report = progress(self.run_dir)
        self.assertEqual(before, self.queue.snapshot())
        self.assertEqual(report['next_owner'], 'human')
        self.assertEqual(report['inspections'], ['a'])
        self.assertEqual(report['issues'], [])
        self.assertEqual(report['progress']['verified'], 0)
        self.assertEqual(report['integration'], 'NOT_TESTED')
        info = report['tasks']['a']
        self.assertEqual((info['state'], info['stage']), ('BUILDING', 'AWAITING_INSPECTION'))
        self.assertEqual(info['proposal'], str(path))
        self.assertEqual(info['receipt'], str(self.run_dir / 'receipts/a-1.json'))
        self.assertEqual(info['worker'], 'provider-a')
        self.assertNotIn('def count(', json.dumps(report))
        key = self.queue.submit('a', dialogue.read(path), worker=info['worker'])
        pending = progress(self.run_dir)
        self.assertEqual(pending['inspections'], [])
        self.assertEqual(pending['next_owner'], 'quality')
        self.assertEqual(pending['tasks']['a']['review_handle'], key)
        self.assertNotIn('proposal', pending['tasks']['a'])
        self.assertNotIn('def count(', json.dumps(pending))

    def test_damaged_evidence_does_not_hide_sibling(self):
        path = self.produce('a')
        self.produce('b')
        receipt = self.run_dir / 'receipts/a-1.json'
        saved = receipt.read_bytes()
        receipt.unlink()
        report = progress(self.run_dir)
        self.assertEqual(report['tasks']['a']['stage'], 'INCOMPLETE_ARTIFACTS')
        self.assertEqual(report['inspections'], ['b'])
        self.assertEqual(report['issues'], ['a'])
        receipt.write_bytes(saved)
        outbox = self.run_dir / 'outbox/a-1.json'
        for target, content in [(path, b'not-json'), (path, b'{}'), (receipt, b'[]'),
                                (receipt, b'{"message":"private content"}'), (outbox, b'{}')]:
            with self.subTest(path=target):
                original = target.read_bytes()
                target.write_bytes(content)
                report = progress(self.run_dir)
                self.assertEqual(report['issues'], ['a'])
                self.assertEqual(report['inspections'], ['b'])
                self.assertEqual(report['tasks']['a']['stage'], 'INVALID_ARTIFACTS')
                self.assertNotIn('private content', json.dumps(report))
                target.write_bytes(original)
        self.assertEqual(progress(self.run_dir)['inspections'], ['a', 'b'])

    def test_coherent_artifacts_for_another_ticket_do_not_pass(self):
        path = self.produce('a')
        state = self.queue.snapshot()
        other = 'different-ticket'
        item = dialogue.read(path)
        path.write_text(json.dumps(dict(item, ticket=other)))
        body = packet(state['plan']['jobs']['a'], other, state['plan']['scope'])
        (self.run_dir / 'outbox/a-1.json').write_text(json.dumps(body))
        receipt = self.run_dir / 'receipts/a-1.json'
        receipt.write_text(json.dumps(dict(dialogue.read(receipt), ticket=other, packet=digest(body))))
        report = progress(self.run_dir)
        self.assertEqual(report['inspections'], [])
        self.assertEqual(report['issues'], ['a'])
        self.assertEqual(report['tasks']['a']['stage'], 'INVALID_ARTIFACTS')

    def test_follow_stops_for_inspection_without_submitting(self):
        self.produce('a')
        with patch('aura.manager.sleep') as delay:
            reports = list(follow(self.run_dir, rounds=3))
        delay.assert_not_called()
        self.assertEqual(len(reports), 1)
        self.assertEqual(reports[0]['inspections'], ['a'])
        self.assertEqual(self.queue.snapshot()['tasks']['a']['state'], 'BUILDING')

    def test_expiry_ignores_stale_proposals(self):
        self.produce('a')
        self.produce('b')
        before = self.queue.snapshot()
        Queue(self.run_dir / 'run.db', clock=lambda: before['tasks']['a']['until']).snapshot()
        expired = progress(self.run_dir)
        self.assertIn('a', expired['issues'])
        self.assertNotIn('a', expired['inspections'])
        self.assertEqual(expired['tasks']['a']['stage'], 'EXPIRED')
        self.assertNotIn('proposal', expired['tasks']['a'])

    def test_cancelled_ignores_stale_proposals(self):
        self.produce('a')
        self.queue.cancel()
        status = progress(self.run_dir)
        self.assertEqual(status['inspections'], [])
        self.assertEqual(status['tasks']['a']['stage'], 'CANCELLED')
        self.assertIsNone(status['next_owner'])

    def test_failed_call_and_closed_dependency_are_distinct(self):
        for name in ('a', 'b'):
            task = self.queue.snapshot()['tasks'][name]
            self.queue.fail_build(name, task['builder'], task['ticket'], 'TIMEOUT')
        status = progress(self.run_dir)
        self.assertEqual(status['state'], 'BLOCKED')
        self.assertEqual(status['issues'], ['a', 'b'])
        self.assertEqual(status['tasks']['a']['failure'], 'TIMEOUT')
        self.assertEqual(status['tasks']['c']['stage'], 'MISSION_CLOSED')
        self.assertEqual(status['tasks']['c']['waiting_for'], ['a', 'b'])

    def test_packet_conflict_is_visible_before_pickup_and_does_not_hide_a_sibling(self):
        self.produce('b')
        (self.run_dir / 'outbox/a-1.json').write_text('{}')
        for report in (progress(self.run_dir), next(follow(self.run_dir, 1))):
            self.assertEqual(report['issues'], ['a'])
            self.assertEqual(report['tasks']['a']['stage'], 'INVALID_ARTIFACTS')
            self.assertEqual(report['inspections'], ['b'])

    def test_missing_outbox_is_recoverable_without_a_second_claim(self):
        path = self.run_dir / 'outbox/a-1.json'
        saved = path.read_bytes()
        path.unlink()
        self.assertEqual(progress(self.run_dir)['tasks']['a']['stage'], 'MISSING_PACKET')
        self.assertEqual(next(follow(self.run_dir))['tasks']['a']['stage'], 'AWAITING_PICKUP')
        self.assertEqual(path.read_bytes(), saved)
        self.assertEqual(self.queue.snapshot()['tasks']['a']['attempt'], 1)

    def test_failed_branch_is_not_a_runnable_dependency(self):
        self.produce('a')
        path = self.produce('b')
        handle = self.queue.submit('b', dialogue.read(path), worker='provider-b')
        self.queue.request_changes('b','quality',handle,'review the target')
        report = progress(self.run_dir)
        self.assertEqual(report['state'], 'OPEN')
        self.assertEqual(report['inspections'], ['a'])
        self.assertEqual(report['tasks']['c']['stage'], 'PREREQUISITE_FAILED')
        self.assertEqual(report['tasks']['c']['blocked_by'], ['b'])

    def test_legacy_status_is_unchanged(self):
        legacy = self.run_dir.parent / 'legacy'
        dialogue.begin(legacy, ROOT / 'examples/pcm')
        dialogue.respond(legacy, 'yes', fixture=True)
        self.assertEqual(progress(legacy), overview(Queue(legacy / 'run.db').snapshot()))
