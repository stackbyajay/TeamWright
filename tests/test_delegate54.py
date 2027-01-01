"""Coordinator tests against the real queue and a trusted local fixture adapter."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import patch

from aura import allocate, delegate, dialogue, manager, onboarding, providers, routing, workforce
from aura.queue import Queue
from tests import test_workforce50 as demo


class Delegate(unittest.TestCase):
    def setUp(self):
        # Reuse the existing local organisation, exam and independently checked fixture.
        self.fixture = demo.Workforce()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.setUp()

    def step(self, q):
        with patch.object(providers, 'propose', side_effect=AssertionError('unexpected execution')):
            report = delegate.step(q.path.parent)
        self.assertEqual(report['provider_calls'], 0)
        self.assertFalse(report['authority_granted'])
        return report

    def verify(self, q, task):
        answer = self.fixture.generate(q, task)
        handle = q.submit(task, answer, worker='provider-' + task)
        return q.check(task, 'quality', handle)['status']

    def test_unapproved_or_unmanaged_never_dispatches(self):
        _, run, _ = self.fixture.offer('draft')
        with redirect_stderr(io.StringIO()):
            self.assertEqual(delegate.main([str(run)]), 2)
        self.assertFalse((run/'run.db').exists())
        run = self.fixture.home / 'unmanaged'
        dialogue.begin(run, demo.SOURCE)
        dialogue.respond(run, 'yes', fixture=True)
        before = Queue(run/'run.db').snapshot()
        with self.assertRaisesRegex(ValueError, 'workforce'):
            delegate.step(run)
        self.assertEqual(Queue(run/'run.db').snapshot(), before)

    def test_separate_inspection_review_and_integration(self):
        _, q = self.fixture.start('success')
        report = self.step(q)
        self.assertEqual(report['awaiting_pickup'], ['a'])
        self.assertEqual(report['tasks']['b']['stage'], 'CAPACITY')
        self.assertEqual(report['tasks']['c']['needs'], ['a', 'b'])
        self.assertEqual(report['tasks']['a']['profile'], demo.MEMBER)
        answer = self.fixture.generate(q, 'a')
        self.assertEqual(self.step(q)['tasks']['a']['stage'], 'AWAITING_INSPECTION')
        handle = q.submit('a', answer, worker='provider-a')
        waiting = self.step(q)
        self.assertEqual(waiting['tasks']['a']['owner'], 'quality')
        self.assertEqual(waiting['claims_observed'], [])
        self.assertEqual(q.check('a', 'quality', handle)['status'], 'PASS')
        for task in 'bc':
            report = self.step(q)
            self.assertEqual(report['claims_observed'], [task])
            self.assertEqual(report['awaiting_pickup'], [task])
            self.assertEqual(self.verify(q, task), 'PASS')
        report = self.step(q)
        self.assertEqual(report['recovery']['integration_gate'], 'READY')
        self.assertEqual(report['integration'], 'NOT_TESTED')
        self.assertEqual(q.join('quality')['status'], 'PASS')
        done = self.step(q)
        self.assertEqual(done['state'], 'READY_FOR_REVIEW')
        self.assertEqual(done['recovery']['integration_gate'], 'COMPLETE')
        self.assertEqual(done['next_owner'], 'human')
        self.assertFalse((q.path.parent/'candidate').exists())
        self.assertNotIn('Manager only.', json.dumps(done))

    def test_failure_allows_independent_work_and_preserves_closed_tickets(self):
        self.fixture.switch('incorrect')
        self.fixture.induct()
        _, q = self.fixture.start('failure')
        self.assertEqual(self.verify(q, 'a'), 'FAIL')
        report = self.step(q)
        self.assertEqual(report['awaiting_pickup'], ['b'])
        self.assertEqual(report['tasks']['c']['blocked_by'], ['a'])
        self.assertEqual(report['recovery']['cases'][0]['cause'], 'IMPLEMENTATION_FAILED')
        self.assertEqual(self.verify(q, 'b'), 'PASS')
        result = self.step(q)
        self.assertEqual(result['state'], 'BLOCKED')
        self.assertTrue(result['replan_allowed'])
        self.assertEqual(result['recovery']['retained'], ['b'])
        self.assertEqual(result['recovery']['integration_gate'], 'WITHHELD')
        self.assertEqual(result, self.step(q))
        self.assertFalse((q.path.parent/'outbox/c-1.json').exists())

    def test_employee_or_project_change_cannot_release_pickup(self):
        project, q = self.fixture.start('changed')
        self.fixture.switch('new-model')
        report = self.step(q)
        self.assertEqual(report['admission_holds'], ['a'])
        self.assertEqual(report['tasks']['a']['stage'], 'WORKFORCE_HOLD')
        self.assertEqual(report['awaiting_pickup'], [])
        packet = q.path.parent/'outbox/a-1.json'
        packet.unlink()
        self.step(q)
        self.assertFalse(packet.exists())
        (project/'design.json').write_text('{}')
        result = self.step(q)
        self.assertFalse(result['approval_current'])
        self.assertEqual(result['awaiting_pickup'], [])
        self.assertFalse(packet.exists())

    def test_restart_recreates_missing_packet_only_and_preserves_conflict(self):
        _, q = self.fixture.start('resume')
        packet = q.path.parent/'outbox/a-1.json'
        before, original = q.snapshot(), packet.read_bytes()
        packet.unlink()
        stream = io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(delegate.main([str(q.path.parent)]), 0)
        result = json.loads(stream.getvalue())
        self.assertEqual(result['awaiting_pickup'], ['a'])
        self.assertEqual(result['claims_observed'], [])
        self.assertEqual(packet.read_bytes(), original)
        packet.write_text('{}')
        report = self.step(q)
        self.assertEqual(report['awaiting_pickup'], [])
        self.assertEqual(report['evidence_gaps'], ['a'])
        self.assertEqual(packet.read_text(), '{}')
        self.assertEqual(before, q.snapshot())

    def test_orphaned_artifact_cannot_spend_an_attempt(self):
        _, q = self.fixture.start('orphan')
        self.assertEqual(self.verify(q, 'a'), 'PASS')
        for folder in ('outbox', 'receipts', 'proposals'):
            conflict = q.path.parent / folder / 'b-1.json'
            conflict.write_text('{}')
            report = self.step(q)
            self.assertEqual(report['claims_observed'], [])
            self.assertEqual(report['tasks']['b']['stage'], 'ARTIFACT_CONFLICT')
            self.assertEqual(report['tasks']['b']['attempt'], 0)
            self.assertEqual(conflict.read_text(), '{}')
            conflict.unlink()
        self.assertEqual(self.step(q)['claims_observed'], ['b'])

    def test_racing_coordinators_share_one_claim(self):
        _, q = self.fixture.start('race')
        self.assertEqual(self.verify(q, 'a'), 'PASS')
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(delegate.step, [q.path.parent]*3))
        self.assertTrue(all(result['awaiting_pickup'] == ['b'] for result in results))
        claims = [e for e in q.snapshot()['events'] if e['action'] == 'CLAIM']
        self.assertEqual([r['task'] for r in claims], ['a', 'b'])
        self.assertEqual(claims[-1]['delegation']['requested_by'], 'engineering')

    def test_named_employees_distinct_until_verification(self):
        fixture = self.fixture
        config = dict(fixture.config, model='second')
        with workforce.connection(fixture.store, write=True) as db:
            workforce.enrol(db, demo.PROJECT, 'second', routing.describe(config, ['counting']))
        onboarding.check(fixture.store, demo.PROJECT, 'second', config, approved=True)
        with workforce.connection(fixture.store) as db:
            spec = allocate.prepare(db, demo.PROJECT, fixture.prepare())
        with patch.object(manager, 'dispatch', return_value={}), \
                patch.object(fixture, 'prepare', return_value=spec):
            _, q = fixture.start('two')
        report = self.step(q)
        self.assertEqual(report['awaiting_pickup'], ['a', 'b'])
        self.assertEqual(report['claims_observed'], ['a', 'b'])
        self.assertEqual({report['tasks'][t]['profile'] for t in 'ab'}, {'primary', 'second'})
        for task in 'ab':
            row = report['tasks'][task]
            self.assertEqual(row['complexity'], 'complex')
            self.assertEqual(row['alternatives_for_review'],
                             list({'primary', 'second'} - {row['profile']}))
        self.assertEqual(self.step(q)['claims_observed'], [])
        q.cancel()
        self.assertEqual(self.step(q)['awaiting_pickup'], [])
