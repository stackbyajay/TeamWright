from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aura import coordination as c


class Coordination(unittest.TestCase):
    def setUp(self):
        self.store = Path(self.enterContext(tempfile.TemporaryDirectory())) / 'review.sqlite'
        self.job = 'tw-ready-123'
        self.sender = 'worker@example.org'
        self.key = (self.job, 'thread001', 'sent001', self.sender)
        self.body = hashlib.sha256(b'synthetic readiness\n').hexdigest()
        self.review = 'qa-lead'

    def pin(self):
        return c.pin(self.store, *self.key, self.review)

    def receive(self):
        return c.receive(self.store, *self.key, 'reply001', self.body)

    def test_restart_and_duplicate_never_reopen_review_or_award_authority(self):
        with patch('socket.socket', side_effect=AssertionError('network')):
            self.assertEqual(self.pin()['status'], 'AWAITING_REPLY')
            self.assertEqual(self.pin()['event'], 'UNCHANGED')
            queued = self.receive()
            self.assertEqual(queued['status'], 'AWAITING_REVIEW')
            self.assertEqual(self.receive()['event'], 'DUPLICATE')
            self.assertEqual(c.pending(self.store), [c.status(self.store, self.job)])
            ack = c.acknowledge(self.store, self.job, self.review, queued['evidence'])
            self.assertEqual(ack['status'], 'ACKNOWLEDGED')
            self.assertFalse(ack['automatic_delivery_verified'] or ack['authority_granted'])
            self.assertEqual(self.receive()['acknowledgement'], ack['acknowledgement'])
            self.assertEqual(c.acknowledge(self.store, self.job, self.review,
                                           queued['evidence'])['event'], 'UNCHANGED')
            self.assertEqual(c.pending(self.store), [])
        for token in (self.sender, 'thread001', 'sent001', 'reply001', 'synthetic readiness'):
            self.assertNotIn(token, json.dumps(queued))
            self.assertNotIn(token.encode(), self.store.read_bytes())

    def test_strict_routing_and_stale_pins(self):
        self.pin()
        for i, wrong in enumerate(('tw-ready-other', 'thread002', 'sent002', 'other@example.org')):
            with self.subTest(field=i):
                changed = list(self.key)
                changed[i] = wrong
                with self.assertRaises(ValueError):
                    c.receive(self.store, *changed, 'reply001', self.body)
                with self.assertRaises(ValueError):
                    c.pin(self.store, *changed, self.review)
        with self.assertRaises(ValueError):
            c.pin(self.store, *self.key, 'another-reviewer')
        with self.assertRaises(ValueError):
            c.receive(self.store, *self.key, 'sent001', self.body)
        self.assertEqual(c.status(self.store, self.job)['status'], 'AWAITING_REPLY')
        self.assertEqual(c.receive(self.store, *self.key[:3], self.sender.upper(),
                                   'reply001', self.body)['event'], 'QUEUED')

    def test_independence_and_explicit_evidence(self):
        for reviewer in ('MUSE', 'Worker', 'not an actor'):
            with self.assertRaises(ValueError):
                c.pin(self.store, *self.key, reviewer)
        self.pin()
        with self.assertRaises(ValueError):
            c.acknowledge(self.store, self.job, self.review, None)
        token = self.receive()['evidence']
        for actor, evidence in [('muse', token), ('reviewer', token), (self.review, self.body)]:
            with self.assertRaises(ValueError):
                c.acknowledge(self.store, self.job, actor, evidence)
        self.assertEqual(c.status(self.store, self.job)['status'], 'AWAITING_REVIEW')

    def test_pin_receive_ack_concurrent_redelivery(self):
        with ThreadPoolExecutor(8) as pool:
            for fn, event in [(self.pin, 'PINNED'), (self.receive, 'QUEUED')]:
                results = list(pool.map(lambda i: fn(), range(12)))
                self.assertEqual(sum(r['event']==event for r in results), 1)
            self.assertEqual(len({r['evidence'] for r in results}), 1)
            token = results[0]['evidence']
            outcomes = list(pool.map(lambda i: c.acknowledge(
                self.store,self.job,self.review,token)['event'],range(12)))
        self.assertEqual(outcomes.count('ACKNOWLEDGED'), 1)

    def test_content_change_holds_exact_message_and_later_duplicates(self):
        self.pin()
        original = self.receive()['evidence']
        conflict = c.receive(self.store, *self.key, 'reply001', '0'*64)
        self.assertEqual(conflict['status'], 'CONFLICT')
        self.assertNotEqual(conflict['conflict'], original)
        self.assertEqual(self.receive()['status'], 'CONFLICT')
        self.assertEqual(c.pending(self.store)[0]['evidence'], original)
        with self.assertRaises(ValueError):
            c.acknowledge(self.store, self.job, self.review, original)

    def test_second_message_after_review_preserves_ack_but_escalates(self):
        self.pin()
        original = self.receive()['evidence']
        prior = c.acknowledge(self.store, self.job, self.review, original)
        c.receive(self.store, *self.key, 'reply002', self.body)
        held, = c.pending(self.store)
        self.assertEqual(held['acknowledgement'], prior['acknowledgement'])
        self.assertEqual(held['status'], 'CONFLICT')
        self.assertEqual(held['evidence'], original)

    def test_prevent_reuse_between_jobs_in_same_mailbox(self):
        self.pin()
        self.receive()
        other = ('tw-ready-other','thread002','sent002',self.sender)
        c.pin(self.store, *other, self.review)
        with self.assertRaises(ValueError):
            c.receive(self.store,*other,'reply001',self.body)
        with self.assertRaises(ValueError):
            c.pin(self.store, 'tw-ready-another','thread003','reply001',self.sender,self.review)
        self.assertEqual(c.receive(self.store,*other,'reply003',self.body)['event'], 'QUEUED')

    def test_reserve_all_conflicting_message_identifiers(self):
        self.pin()
        self.receive()
        other = ('tw-ready-other', 'thread002', 'sent002', self.sender)
        c.pin(self.store, *other, self.review)
        for reply in ('reply002', 'reply003'):
            self.assertEqual(c.receive(self.store, *self.key, reply, self.body)['event'], 'CONFLICT')
            with self.assertRaises(ValueError):
                c.receive(self.store, *other, reply, self.body)
            with self.assertRaises(ValueError):
                c.pin(self.store, 'tw-ready-third', 'thread003', reply, self.sender, self.review)
        for reply in ('reply002', 'reply003'):
            replay = c.receive(self.store, *self.key, reply, self.body)
            self.assertEqual((replay['event'], replay['status']), ('DUPLICATE', 'CONFLICT'))

    def test_detect_erased_ack_or_conflict(self):
        for field in ('ack', 'conflict'):
            with self.subTest(field=field):
                self.store.unlink(missing_ok=True)
                self.pin()
                c.acknowledge(self.store, self.job, self.review, self.receive()['evidence'])
                if field == 'conflict':
                    c.receive(self.store, *self.key, 'reply002', self.body)
                with closing(sqlite3.connect(self.store)) as db, db:
                    db.execute(f'UPDATE readiness_v1 SET {field}=NULL')
                with self.assertRaises(ValueError):
                    c.status(self.store, self.job)
                with self.assertRaises(ValueError):
                    self.receive()

    def test_reject_foreign_store_bad_input_and_changed_records(self):
        with closing(sqlite3.connect(self.store)) as db:
            db.execute('CREATE TABLE data (value TEXT)')
            with self.assertRaises(ValueError):
                self.pin()
            self.assertEqual(db.execute('SELECT name FROM sqlite_master').fetchall(), [('data',)])
        self.store.unlink()
        self.pin()
        for value in (True, {'text':'body'}, 'response', '0'*65):
            with self.assertRaises(ValueError):
                c.receive(self.store, *self.key, 'reply001', value)
        self.receive()
        with closing(sqlite3.connect(self.store)) as db, db:
            db.execute('UPDATE readiness_v1 SET body_sha256=?', ('f'*64,))
        with self.assertRaises(ValueError):
            c.pending(self.store)

    def test_distinct_cli_processes(self):
        def cli(action,*args):
            raw = subprocess.check_output([sys.executable, '-B', '-m', 'aura.coordination',
                                           action, str(self.store), *args],
                                          cwd=Path(__file__).resolve().parents[1])
            return json.loads(raw)
        cli('pin', *self.key, self.review)
        row = cli('receive', *self.key, 'reply001', self.body)
        self.assertEqual(cli('receive', *self.key, 'reply001', self.body)['event'],'DUPLICATE')
        self.assertEqual(cli('pending')[0]['evidence'], row['evidence'])
        cli('ack', self.job, self.review, row['evidence'])
        self.assertEqual(cli('pending'),[])
