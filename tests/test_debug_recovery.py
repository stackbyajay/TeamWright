"""Real interrupted coordinators, independent checks and fail-closed resumption."""
import fcntl
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import adapter_runtime, debug_worker, repair_queue
from aura.queue import Queue
from tools import qualify830, repair_periods


class DebugCase(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'trial'

    def test_trust_required_before_work(self):
        with self.assertRaisesRegex(ValueError, 'trusted'):
            qualify830.qualify(self.root, trusted=False)
        self.assertFalse(self.root.exists())

    def test_diagnostic_errors_or_skips_do_not_count_as_failures(self):
        for body in ['self.skipTest("skip")', 'raise RuntimeError()', 'self.assertTrue(True)']:
            tests = {'test_x.py': 'import unittest\nclass X(unittest.TestCase):\n'
                     '    def test_x(self): ' + body}
            with self.subTest(body=body), self.assertRaises(ValueError):
                debug_worker.solve(dict(ticket='one', files={'x.py': 'a = 2 + 1'}, public_tests=tests))

    def test_concurrent_coordinator_is_refused(self):
        self.root.mkdir()
        with (self.root / 'coordinator.lock').open('w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                repair_periods.resume(self.root, trusted=True)

    def test_unsubstantiated_diagnosis_never_reaches_the_queue(self):
        repair_periods.start(self.root)
        run = self.root / 'run'
        queue = Queue(run / 'run.db')
        draft, tests = repair_periods.challenge('a')
        task = queue.snapshot()['tasks']['a']
        request = dict(ticket=task['ticket'], files=draft, public_tests=tests)
        fake = debug_worker.solve(request)
        fake['evidence'] = {}
        with patch.object(adapter_runtime, 'invoke', return_value=fake):
            with self.assertRaisesRegex(ValueError, 'replay mismatch'):
                repair_queue.advance(run, 'a', draft, tests, b'x', reviewer='quality', trusted=True)
        self.assertFalse(any(e['action'] == 'SUBMIT' for e in queue.snapshot()['events']))

    def test_interrupted_pickup_without_journal_is_held(self):
        repair_periods.start(self.root)
        run = self.root / 'run'
        queue = Queue(run / 'run.db')
        task = queue.snapshot()['tasks']['a']
        queue.pickup('a', task['builder'], task['ticket'], 'debug-a')
        with patch.object(adapter_runtime, 'invoke') as invoke:
            with self.assertRaisesRegex(ValueError, 'reservation'):
                repair_periods.resume(self.root, trusted=True)
            invoke.assert_not_called()

    def test_changed_packet_is_refused_before_worker_start(self):
        repair_periods.start(self.root)
        path = self.root / 'run/outbox/a-1.json'
        path.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'refuse to replace a different artifact'):
            repair_periods.resume(self.root, trusted=True)
        self.assertEqual(adapter_runtime.records(self.root / 'run/run.db'), [])

    def test_killed_coordinators_preserve_the_application_and_receipts(self):
        report = qualify830.qualify(self.root, trusted=True)
        self.assertEqual(report, json.loads((self.root / 'evidence.json').read_bytes()))
        self.assertEqual(report['recovery'], dict(signal='SIGKILL', same_worker=True,
                         same_submission=True, same_archive=True,
                         checkpoints=['worker', 'submitted', 'published']))
        self.assertEqual(report['provider_calls'], 0)
        self.assertEqual(report['adapter_calls'], 3)
        self.assertEqual(report['submissions'], 3)
        self.assertEqual(report['joins'], 1)
        self.assertTrue(report['clean_control_identical'])
        self.assertEqual(report['recipient']['status'], 'PASS')
        self.assertEqual(set(report['repairs']), {v[0] for v in repair_periods.FAULTS.values()})
        for repair in report['repairs'].values():
            self.assertTrue(repair['fixed'] and repair['preserved'])
            self.assertTrue(all(repair['after'].values()))
            self.assertEqual(sum(not e['failed'] for e in repair['candidates']), 1)
        run = self.root / 'recovery'
        receipt = run / 'run/debug/a.json'
        original = receipt.read_bytes()
        receipt.write_text('{}')
        with self.assertRaisesRegex(ValueError, 'different artifact'):
            repair_periods.resume(run, trusted=True)
        receipt.write_bytes(original)
        with sqlite3.connect(run / 'run/run.db') as con:
            con.execute("DELETE FROM agent_calls WHERE task='a'")
        with patch.object(adapter_runtime, 'invoke') as invoke:
            with self.assertRaisesRegex(ValueError, 'reservation'):
                repair_periods.resume(run, trusted=True)
            invoke.assert_not_called()
