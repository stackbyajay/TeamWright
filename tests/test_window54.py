"""An unavailable first employee must not strand an independent second assignment."""
from copy import deepcopy
import os
from unittest import TestCase
from unittest.mock import patch

from aura import audit, delegate, manager, onboarding, routing, workforce
from aura.progress import progress
from tests import test_workforce50 as demo


class Window(TestCase):
    def setUp(self):
        fixture = self.fixture = demo.Workforce()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        second = dict(fixture.config, model='second')
        with workforce.connection(fixture.store, write=True) as db:
            workforce.enrol(db, demo.PROJECT, 'second', routing.describe(second, ['counting']))
        onboarding.check(fixture.store, demo.PROJECT, 'second', second, approved=True)
        spec = fixture.prepare()
        spec['limits']['workers'] = 1
        with patch.object(manager, 'dispatch', return_value={}), \
                patch.object(fixture, 'prepare', return_value=spec):
            self.project, self.q = fixture.start('single-slot')
        self.run = self.q.path.parent

    def test_independent_work_uses_free_slot_and_the_original_owner(self):
        self.assertEqual(progress(self.run)['dispatchable'], ['a'])
        with self.assertRaisesRegex(ValueError, 'outside eligible window'):
            self.q.claim('b', 'engineer-b')
        self.fixture.switch('updated')
        report = progress(self.run)
        self.assertEqual(report['dispatchable'], ['b'])
        self.assertEqual(report['tasks']['a']['stage'], 'WORKFORCE_HOLD')
        self.assertEqual(report['supervision']['admission_holds'], ['a'])
        self.assertFalse(report['supervision']['evidence_gaps'])
        with self.assertRaisesRegex(ValueError, 'workforce'):
            self.q.claim('a', 'engineer-a')
        result = delegate.step(self.run)
        self.assertEqual(result['awaiting_pickup'], ['b'])
        self.assertEqual(result['recovery']['cases'][0]['cause'], 'WORKFORCE_HOLD')
        self.assertEqual(result['tasks']['b']['profile'], 'second')
        self.assertEqual(result['tasks']['a']['attempt'], 0)
        self.assertEqual(result['tasks']['c']['stage'], 'DEPENDENCY')
        self.assertEqual(result['slots']['free'], 0)
        self.assertEqual(delegate.step(self.run)['claims_observed'], [])

    def test_audit_replays_the_recorded_window_without_a_live_registry(self):
        self.fixture.switch('updated')
        manager.dispatch(self.run)
        state = self.q.snapshot()
        self.assertEqual(state['events'][-1]['workforce_hold'], ['a'])
        self.assertNotIn('evidence_hold', state['events'][-1])
        with patch.dict(os.environ, AURA_WORKFORCE=''):
            audit._schedule(state)
        for bad in [None, [], ['a', 'a'], ['b'], ['c'], ['bad']]:
            changed = deepcopy(state)
            event = changed['events'][-1]
            if bad is None:
                del event['workforce_hold']
            else:
                event['workforce_hold'] = bad
            with self.subTest(hold=bad), self.assertRaises(ValueError):
                audit._schedule(changed)

    def test_unavailable_workforce_preserves_all_attempts(self):
        with patch.dict(os.environ, AURA_WORKFORCE=''):
            report = delegate.step(self.run)
            self.assertEqual(report['admission_holds'], ['a', 'b'])
            self.assertEqual(report['claims_observed'], [])
            self.assertEqual(report['slots']['free'], 1)
        self.assertEqual(delegate.step(self.run)['claims_observed'], ['a'])

    def test_skip_cannot_bypass_an_outdated_approval(self):
        self.fixture.switch('updated')
        design = self.project/'design.json'
        design.write_text('{}')
        report = delegate.step(self.run)
        self.assertFalse(report['approval_current'])
        self.assertEqual(report['claims_observed'], [])
        with self.assertRaises(ValueError):
            self.q.claim('b', 'engineer-b')
        self.assertEqual(self.q.snapshot()['tasks']['b']['attempt'], 0)

    def test_stray_output_holds_only_that_job_before_claim(self):
        for folder in ('outbox','receipts','proposals'):
            path=self.run/folder/'a-1.json'
            path.parent.mkdir(exist_ok=True)
            path.write_text('{}')
            with self.assertRaises(ValueError):
                self.q.claim('a','engineer-a')
            self.assertEqual(progress(self.run)['dispatchable'],['b'])
            self.assertEqual(self.q.snapshot()['tasks']['a']['attempt'],0)
            path.unlink()
        path.write_text('{}')
        report=delegate.step(self.run)
        self.assertEqual(report['awaiting_pickup'],['b'])
        self.assertEqual(report['tasks']['a']['stage'],'ARTIFACT_CONFLICT')
        self.assertEqual(report['evidence_gaps'],['a'])
        self.assertEqual(delegate.step(self.run)['claims_observed'],[])
        self.assertEqual(path.read_text(),'{}')
        state=self.q.snapshot()
        self.assertEqual(state['events'][-1]['artifact_hold'],['a'])
        audit._schedule(state)
        del state['events'][-1]['artifact_hold']
        with self.assertRaises(ValueError):
            audit._schedule(state)


class PerTaskAdmission(TestCase):
    def test_held_credit_does_not_mask_same_employees_other_permitted_trial(self):
        from aura import allocate, dialogue
        fixture = demo.Workforce()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        with workforce.connection(fixture.store, write=True) as db:
            profile = routing.describe(fixture.config,['counting','newskill'])
            fixture.member = workforce.enrol(db,demo.PROJECT,demo.MEMBER,profile,
                                             previous=fixture.member['id'])
        fixture.induct()
        before = fixture.home/'pre-certification.sqlite'
        workforce.backup(fixture.store,before)
        fixture.certify()
        spec = dialogue.read(demo.SOURCE/'design.json')
        spec['routing'] = dict(needs=dict(build_target=['newskill'], build_log=['counting'],
                                         build_report=['counting']))
        with workforce.connection(fixture.store) as db:
            planned = allocate.prepare(db,demo.PROJECT,spec)
        with patch.object(manager,'dispatch',return_value={}), patch.object(fixture,'prepare',return_value=planned):
            _, queue = fixture.start('one-credit-lost')
        with patch.dict(os.environ,AURA_WORKFORCE=str(before)):
            self.assertEqual(progress(queue.path.parent)['dispatchable'],['b'])
            r = delegate.step(queue.path.parent)
            self.assertEqual(r['awaiting_pickup'],['b'])
            self.assertEqual(r['tasks']['a']['attempt'],0)
            self.assertEqual(delegate.step(queue.path.parent)['claims_observed'],[])
            state = queue.snapshot()
            self.assertEqual(state['events'][-1]['workforce_hold'],['a'])
            audit._schedule(state)
            del state['events'][-1]['workforce_hold']
            with self.assertRaises(ValueError):
                audit._schedule(state)
