"""Force a peer to claim the same task and pause before publishing its packet."""
from unittest.mock import patch
import unittest

from aura import delegate
from aura.queue import Queue
from tests import test_delegate54 as original


class Publication(unittest.TestCase):
    def exercise(self, change=None):
        fixture = original.Delegate()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        _, queue = fixture.fixture.start('publication')
        self.assertEqual(fixture.verify(queue,'a'), 'PASS')
        task = 'b'
        if change == 'handoff':
            fixture.step(queue)
            self.assertEqual(fixture.verify(queue,'b'), 'PASS')
            task = 'c'
        take = Queue.claim
        packet = queue.path.parent/'outbox'/f'{task}-1.json'

        def race(loser, *args, **kwargs):
            # Another coordinator wins after our snapshot. Its publisher has
            # not yet run when our transaction observes the existing claim.
            take(queue, *args, **kwargs)
            try:
                return take(loser, *args, **kwargs)
            finally:
                if change == 'model':
                    fixture.fixture.switch('changed')
                if change == 'conflict':
                    packet.write_text('{}')
                if change == 'handoff':
                    (queue.path.parent/'receipts'/'b-1.json').unlink()
                if change == 'cancel':
                    queue.cancel()

        with patch.object(Queue,'claim',race):
            report = delegate.step(queue.path.parent)
        self.assertEqual(report['claims_observed'], [task])
        self.assertEqual([r['task'] for r in queue.snapshot()['events']
                          if r['action']=='CLAIM'], list('abc' if task=='c' else 'ab'))
        return report, queue, packet

    def test_publish_existing_ticket_in_same_cycle(self):
        report, q, packet = self.exercise()
        self.assertEqual(report['awaiting_pickup'], ['b'])
        self.assertEqual(report['evidence_gaps'], [])
        packet.unlink()
        self.assertEqual(delegate.step(q.path.parent)['claims_observed'], [])
        self.assertTrue(packet.exists())
        self.assertEqual(q.snapshot()['tasks']['b']['attempt'],1)

    def test_model_switch_between_claim_and_publication(self):
        report, _, packet = self.exercise('model')
        self.assertFalse(packet.exists())
        self.assertEqual(report['awaiting_pickup'], [])
        self.assertIn('b', report['admission_holds'])

    def test_missing_dependency_receipt(self):
        report, _, packet = self.exercise('handoff')
        self.assertFalse(packet.exists())
        self.assertEqual(report['awaiting_pickup'], [])
        self.assertIn('b',report['evidence_gaps'])

    def test_conflicting_peer_packet_is_preserved(self):
        report, _, packet = self.exercise('conflict')
        self.assertEqual(packet.read_text(), '{}')
        self.assertEqual(report['awaiting_pickup'], [])
        self.assertIn('b', report['evidence_gaps'])

    def test_cancellation_during_the_gap(self):
        report, _, packet = self.exercise('cancel')
        self.assertFalse(packet.exists())
        self.assertEqual(report['state'], 'CANCELLED')

    def test_model_switch_at_actual_publication(self):
        f = original.Delegate()
        self.addCleanup(f.doCleanups)
        f.setUp()
        _, q = f.fixture.start('restore')
        packet = q.path.parent/'outbox'/'a-1.json'
        packet.unlink()
        real = delegate._restore_allowed

        def changed(*args):
            allowed = real(*args)
            self.assertTrue(allowed)
            f.fixture.switch('changed')
            return allowed

        with patch.object(delegate,'_restore_allowed',changed):
            result = delegate.step(q.path.parent)
        self.assertFalse(packet.exists())
        self.assertEqual(result['awaiting_pickup'], [])
        self.assertIn('a',result['admission_holds'])

    def test_model_switch_before_claim_leaves_the_attempt_unused(self):
        f = original.Delegate()
        self.addCleanup(f.doCleanups)
        f.setUp()
        _, q = f.fixture.start('handover')
        self.assertEqual(f.verify(q,'a'), 'PASS')
        take = Queue.claim

        def changed(instance, *args, **kwargs):
            f.fixture.switch('changed')
            return take(instance, *args, **kwargs)

        with patch.object(Queue,'claim',changed):
            result = delegate.step(q.path.parent)
        self.assertEqual(result['tasks']['b']['attempt'],0)
        self.assertEqual(result['awaiting_pickup'], [])
        self.assertIn('b',result['admission_holds'])
        self.assertFalse((q.path.parent/'outbox'/'b-1.json').exists())
