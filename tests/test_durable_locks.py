"""Hold real local leases and SQLite locks across supervisor restarts."""
import json
import os
import time
import unittest
from unittest.mock import patch

from aura.durable import launch
from aura.review_store import Store, create, lease
from tests import test_durable as fixture


class DurableLocks(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, NOTIFY_SOCKET=''))
        fixture.Durable.setUp(self)  # Temporary home and loopback endpoint only.
        self.marker = self.home / 'service-failure.json'

    def prepare(self, **limits):
        create(self.home, {'0': fixture.body(0)}, self.port, limits=fixture.short(**limits))
        self.store = Store(self.home)
        self.addCleanup(self.store.db.close)

    def start(self, role='run'):
        args = () if role == 'run' else ('0',)
        child = launch(role, self.home, *args)

        def reap():
            if child.poll() is None:
                child.kill()
            child.wait(timeout=3)

        self.addCleanup(reap)
        return child

    def check_failure(self, service, error, timeout):
        self.assertNotEqual(service.wait(timeout=timeout), 0)
        marker = json.loads(self.marker.read_text())
        self.assertEqual(set(marker), {'error', 'utc'})
        self.assertEqual(marker['error'], error)
        self.assertGreater(marker['utc'], 0)

    def blocked_worker(self, phase, bound):
        with lease(self.home, 'worker') as held:
            self.assertTrue(held)
            before = self.store.read('0')
            self.assertEqual(before['status'], phase)
            started = time.monotonic()
            self.check_failure(self.start(), 'TimeoutError', bound + 3)
            self.assertGreaterEqual(time.monotonic() - started, bound)
            self.assertEqual(self.store.read('0'), before)
        self.check_restart()

    def check_restart(self):
        self.assertTrue(self.marker.exists())
        self.assertEqual(self.start().wait(timeout=15), 0)
        self.assertFalse(self.marker.exists())
        result = self.store.snapshot()
        self.assertEqual(result['jobs']['0']['status'], 'COMPLETED')
        self.assertEqual(result['jobs']['0']['answer'], fixture.ANSWER)
        self.assertEqual(result['attempts'], {'0': 'current'})
        self.assertEqual(sum(e['kind'] == 'DISPATCH' for e in result['events']), 1)
        self.assertEqual(self.posts, [fixture.body(0)])

    def test_pending_worker_lease(self):
        self.prepare(startup=3, stale=9, first_answer=10, total=15)
        self.blocked_worker('PENDING', self.store.limits.startup)

    def test_buffered_worker_lease(self):
        # Checkpoint the first frame, then let the real transport finish alone.
        self.prepare(startup=9, stale=3, silence=5, first_answer=10, total=15)
        self.stream = 'pause'
        worker = self.start('worker')
        fixture.wait_for(lambda: self.store.read('0')['status'] == 'RUNNING')
        transport = self.start('transport')
        fixture.wait_for(lambda: self.store.read('0')['cursor'] == 1)
        worker.kill()
        worker.wait(timeout=3)
        self.pulse.set()
        self.assertEqual(transport.wait(timeout=4), 0)
        self.assertEqual(self.posts, [fixture.body(0)])
        self.blocked_worker('BUFFERED', self.store.limits.stale)
        events = self.store.snapshot()['events']
        self.assertEqual([e['cursor'] for e in events if e['kind'] == 'WORKER_RECOVERED'], [1])

    def test_sqlite_writer_blocks_waiting_supervisor(self):
        self.prepare(startup=15, stale=5, first_answer=10, total=18)
        with lease(self.home, 'worker') as held:
            self.assertTrue(held)
            service = self.start()
            fixture.wait_for(lambda: any(e['kind'] == 'SERVICE_START'
                                         for e in self.store.snapshot()['events']))
            # Reserve SQLite's only writer after the supervisor has started.
            db = self.store.db
            busy_ms, = db.execute('PRAGMA busy_timeout').fetchone()
            db.execute('BEGIN IMMEDIATE')
            try:
                locked = time.monotonic()
                self.check_failure(service, 'OperationalError', busy_ms / 1000 + 3)
                self.assertGreaterEqual(time.monotonic() - locked, busy_ms / 1000 - .1)
                self.assertTrue(db.in_transaction)
            finally:
                db.rollback()
        self.assertEqual(self.store.read('0')['status'], 'PENDING')
        self.assertFalse(self.posts)
        self.check_restart()
