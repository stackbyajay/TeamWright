"""Original Python adaptations of Lauren Tan's Noodle scheduling scenarios.

These exercise TeamWright's local SQLite queue. No Go code or runtime is used.
Pending review and dispatch eligibility
https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/loop/pending_review_test.go#L178-L214
https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/loop/orders_test.go#L873-L973
Crash replay and preservation of a completed task's identity
https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/loop/orders_test.go#L435-L485
https://github.com/poteto/noodle/blob/82d2921c52370f23f29086de81ccfb600939c037/loop/loop_merge_reconcile_test.go#L529-L606
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aura.queue import Queue, ready
from tests.test_engineering import proposal
from tests.test_queue import mission


class NoodleContracts(TestCase):
    def setUp(self):
        self.db = Path(self.enterContext(TemporaryDirectory())) / 'project.db'

    def test_pending_review_skips_only_its_target_after_restart(self):
        queue = Queue(self.db, clock=lambda: 100)
        queue.create(mission(two=True), cap=2)
        ticket = queue.claim('a', 'alice', seconds=1)['ticket']
        candidate = queue.submit('a', dict(proposal(), ticket=ticket))

        # The original building lease has elapsed. Its submission still owns a slot.
        resumed = Queue(self.db, clock=lambda: 102)
        self.assertEqual(ready(resumed.snapshot()), ['b'])
        with self.assertRaisesRegex(ValueError, 'task unavailable'):
            resumed.claim('a', 'replacement')
        resumed.claim('b', 'bob')
        self.assertEqual(resumed.check('a', 'qa', candidate)['status'], 'PASS')
        state = resumed.snapshot()
        self.assertEqual(state['tasks']['b']['state'], 'BUILDING')
        self.assertEqual([e['task'] for e in state['events'] if e['action'] == 'CLAIM'],
                         ['a', 'b'])

    def test_lost_submit_acknowledgement_never_releases_a_dependency(self):
        plan = mission(two=True)
        plan['jobs']['b']['needs'] = ['a']
        queue = Queue(self.db)
        queue.create(plan)
        reply = dict(proposal(), ticket=queue.claim('a', 'alice')['ticket'])
        candidate = queue.submit('a', reply)
        committed = queue.snapshot()

        # The caller resends after the commit. TeamWright rejects the duplicate.
        resumed = Queue(self.db)
        with self.assertRaisesRegex(ValueError, 'inactive assignment'):
            resumed.submit('a', reply)
        with self.assertRaisesRegex(ValueError, 'task unavailable'):
            resumed.claim('b', 'bob')
        self.assertEqual(resumed.snapshot(), committed)
        self.assertEqual(resumed.check('a', 'qa', candidate)['status'], 'PASS')
        self.assertEqual(ready(resumed.snapshot()), ['b'])
        self.assertEqual([e['task'] for e in resumed.snapshot()['events']
                          if e['action'] == 'SUBMIT'], ['a'])

    def test_replayed_completion_keeps_one_verified_integration(self):
        queue = Queue(self.db)
        queue.create(mission())
        ticket = queue.claim('a', 'alice')['ticket']
        candidate = queue.submit('a', dict(proposal(), ticket=ticket))
        self.assertEqual(queue.check('a', 'qa', candidate)['status'], 'PASS')
        result = queue.join('qa')
        self.assertEqual(result['status'], 'PASS')
        committed = queue.snapshot()

        resumed = Queue(self.db)
        with self.assertRaises(ValueError):
            resumed.check('a', 'qa', candidate)
        with self.assertRaises(ValueError):
            resumed.join('qa')
        state = resumed.snapshot()
        self.assertEqual(state, committed)
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        self.assertEqual([e['task'] for e in state['events'] if e['action'] == 'CHECKED'],
                         ['a'])
        self.assertEqual([e['candidate'] for e in state['events'] if e['action'] == 'JOINED'],
                         [result['candidate']])
