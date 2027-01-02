"""Offline TeamWright regressions inspired by Paperclip's MIT tests.

The scenarios below are original Python adaptations. The references identify
the upstream cases, not code to import or run.

* "does not reopen an old result after a newer task execution exists"
  https://github.com/paperclipai/paperclip/blob/bc1c45f85e38d2458fe77c01d87f59968886265c/server/src/services/native-runtime/native-workspace-finalizer.test.ts#L451
* "grants bootstrap_retry on Turn 2+ pre-activation" with no turn activity
  https://github.com/paperclipai/paperclip/blob/bc1c45f85e38d2458fe77c01d87f59968886265c/server/src/services/native-runtime/native-codex-exit-and-preturn-timeout-classification.test.ts#L534
* "extracts non-sensitive harness, model, and effort" and "rejects unknown keys"
  https://github.com/paperclipai/paperclip/blob/bc1c45f85e38d2458fe77c01d87f59968886265c/server/src/services/task-model-override.test.ts#L8
  https://github.com/paperclipai/paperclip/blob/bc1c45f85e38d2458fe77c01d87f59968886265c/packages/shared/src/task-model-override.test.ts#L115
"""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

from aura import routing
from aura.queue import Queue
from tests import test_dispatch813 as fixtures
from tests.test_engineering import proposal
from tests.test_queue import mission
from tests.test_routing47 import BASIS, issued, rule
from tools import dispatch813 as dispatch


class LeaseRecovery(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.now = 1000
        db = Path(tmp.name) / 'queue.db'
        self.original = Queue(db, lambda: self.now)
        self.restarted = Queue(db, lambda: self.now)
        self.original.create(mission())
        ticket = self.original.claim('a', 'builder')['ticket']
        self.cid = self.original.submit('a', dict(proposal(), ticket=ticket))

    def test_late_pass_cannot_commit_during_replacement_check(self):
        # Both attempts check the same submission. Only the lease token differs.
        active, finish = Event(), Event()

        def review(*args, reviewer, **kwargs):
            if reviewer == 'replacement':
                active.set()
                self.assertTrue(finish.wait(10))
                return {'status': 'TIMEOUT'}
            self.now += 181
            self.next_check = pool.submit(self.restarted.check, 'a', 'replacement', self.cid)
            self.assertTrue(active.wait(10))
            return {'status': 'PASS'}

        with ThreadPoolExecutor(1) as pool, patch('aura.queue.verify', side_effect=review):
            try:
                with self.assertRaisesRegex(ValueError, 'superseded check'):
                    self.original.check('a', 'original', self.cid)
                self.assertEqual(self.restarted.snapshot()['tasks']['a']['history'], [])
            finally:
                finish.set()
            self.assertEqual(self.next_check.result()['status'], 'TIMEOUT')
        task = self.restarted.snapshot()['tasks']['a']
        self.assertEqual(task['state'], 'QUEUED')
        self.assertEqual([r['status'] for r in task['history']], ['TIMEOUT'])

    def test_late_integration_failure_cannot_replace_completed_join(self):
        from aura.queue import integrate

        self.original.check('a', 'qa', self.cid)

        def interrupted(*args):
            self.now += 901
            with patch('aura.queue.integrate', integrate):
                self.assertEqual(self.restarted.join('new-qa')['status'], 'PASS')
            return {'status': 'FAIL'}

        with patch('aura.queue.integrate', side_effect=interrupted):
            with self.assertRaisesRegex(ValueError, 'join superseded'):
                self.original.join('old-qa')
        state = self.restarted.snapshot()
        self.assertEqual(state['state'], 'READY_FOR_REVIEW')
        self.assertEqual(state['integration']['reviewer'], 'new-qa')
        self.assertEqual([e['status'] for e in state['events'] if e['action'] == 'JOINED'],
                         ['PASS'])


class DispatchBoundary(TestCase):
    def setUp(self):
        fixtures.Run.setUpClass()
        self.run_fixture = fixtures.Run()
        self.addCleanup(self.run_fixture.doCleanups)
        self.run_fixture.setUp()
        self.options = self.run_fixture.args_for()
        self.second = dispatch.ids(1)[1] + '.diagnose'

    def interrupt(self, *, durable):
        record = dispatch.record

        def save(home, label, entry):
            if label == self.second + '.reserved':
                if durable:
                    record(home, label, entry)
                raise TimeoutError('simulated storage timeout')
            record(home, label, entry)

        with patch.object(dispatch, 'record', save), self.assertRaises(TimeoutError):
            dispatch._run(**self.options)
        self.assertEqual(len(self.run_fixture.calls), 1)

    def test_timeout_before_second_reservation_resumes_only_unstarted_work(self):
        self.interrupt(durable=False)
        result = dispatch._run(**self.options)
        self.assertEqual(result['uncertain'], [])
        self.assertEqual(self.run_fixture.calls, [(k, 'diagnose') for k in dispatch.ids(1)])

    def test_same_timeout_after_durable_reservation_blocks_reissue(self):
        # Reopening cannot tell whether the transport was called. Even this
        # simulated failure immediately before transport must consume the slot.
        self.interrupt(durable=True)
        with self.assertRaisesRegex(ValueError, 'unresolved charge'):
            dispatch._run(**self.options)
        result = dispatch._run(**dict(self.options, transport=None))
        self.assertEqual(result['uncertain'], [self.second])
        self.assertEqual(result['reserved_unknown_microusd'], dispatch.MAX_STAGE)
        self.assertIsNone(result['cumulative_microusd'])
        self.assertEqual(len(self.run_fixture.calls), 1)


class Delegation(TestCase):
    def test_redacted_key_change_invalidates_evidence_even_for_same_model(self):
        def describe(key):
            return routing.describe(dict(kind='openai', model='example', key_env=key), [])

        original = describe('EXAMPLE_A')
        changed = describe('EXAMPLE_B')
        evidence = issued('engineer', original, ['parse', 'validate'])
        spec = rule({'engineer': original}, [evidence])
        plan, blockers = routing.plan(spec, BASIS)
        self.assertFalse(blockers)
        self.assertEqual(plan['assignments']['a']['mode'], 'EVIDENCED')
        self.assertNotIn('EXAMPLE_A', json.dumps([original, plan]))
        self.assertNotIn('EXAMPLE_B', json.dumps(changed))
        with self.assertRaisesRegex(ValueError, 'qualification does not match'):
            routing.plan(rule({'engineer': changed}, [evidence]), BASIS)
        with self.assertRaisesRegex(ValueError, 'invalid named profile'):
            routing.plan(rule({'engineer': dict(original, reasoningEffort='high')}, [evidence]), BASIS)
