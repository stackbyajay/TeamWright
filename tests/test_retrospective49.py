"""Independent clocks, approved local fixture inputs and a durable operator register."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
import unittest
from unittest.mock import patch

from aura import retrospective as study
from aura import manager, worker
from tests import test_supervision47 as fixtures


NOTE = dict(reason='A reviewed decoder was reusable.', missed='No reuse inventory.',
            change='Inventory reviewed components before estimating.',
            author='programme', evidence='The reviewed fixture and receipt match.')


class Timing(unittest.TestCase):
    def start(self, routed=True):
        self.team = fixtures.Supervision()
        self.addCleanup(self.team.doCleanups)
        self.team.start(routed=routed)
        self.run, self.q = self.team.root, self.team.q
        self.db = self.run.parent / 'lessons.sqlite'

    def add(self, task='a', **changes):
        return study.record(self.run, self.db, task, **dict(NOTE, **changes))

    def test_initial_claim_is_not_work_and_follow_up_does_not_expire(self):
        self.start()
        before = self.q.snapshot()
        now = before['events'][-1]['at']
        first = study.report(self.run, now=now)
        self.assertEqual(first['tasks']['a']['outcome'], 'NOT_STARTED')
        self.assertIsNone(first['tasks']['a']['actual_seconds'])
        self.assertEqual(first['tasks']['c']['waiting_for'], ['a','b'])
        late = study.report(self.run, now=now+5000)
        self.assertEqual(late['tasks']['b']['incident'], 'LEASE_DUE_FOR_RECONCILIATION')
        self.assertEqual(late['overall']['outcome'], 'OVERRUN')
        self.assertEqual(before, self.q.snapshot())
        with self.assertRaises(ValueError):
            self.add()
        self.assertFalse(self.db.exists())

    def test_late_work_can_still_finish_and_review_is_excluded(self):
        self.start(routed=False)
        state = self.q.snapshot()
        task = state['tasks']['a']
        start = state['events'][-1]['at'] + 2
        self.q.clock = lambda: start
        self.q.pickup('a',task['builder'],task['ticket'],'fixture-editor')
        high = state['plan']['scope']['work']['a']['build_minutes'][1] * 60
        self.assertEqual(study.report(self.run, now=start+high)['tasks']['a']['outcome'], 'IN_PROGRESS')
        self.assertEqual(study.report(self.run, now=start+high+1)['tasks']['a']['outcome'], 'OVERRUN')
        self.q.clock = lambda: start+high+20
        filename, = state['plan']['jobs']['a']['files']
        source = (self.team.project / 'reference' / filename).read_text()
        handle = self.q.submit('a',dict(ticket=task['ticket'],files={filename:source}),worker='fixture-editor')
        self.q.clock = lambda: start+high+40
        self.q.check('a','quality',handle)
        row = study.report(self.run, now=self.q.clock())['tasks']['a']
        self.assertEqual((row['outcome'], row['actual_seconds'], row['review_wait_seconds']),
                         ('LATE', high+20, 20))
        with patch.object(study.time,'time',return_value=self.q.clock()):
            note=self.add(reason='Pickup required an unplanned interface check.')
        self.assertEqual(note['outcome'], 'LATE')

    def test_early_is_only_after_verification_and_can_be_reused_by_project(self):
        self.start()
        self.team.routed_review('a')
        result=study.report(self.run)
        row=result['tasks']['a']
        self.assertEqual(row['outcome'],'EARLY')
        self.assertIsNotNone(row['provider_seconds'])
        self.assertIn('reduced',result['alerts'][0]['question'])
        with ThreadPoolExecutor(3) as pool:
            outputs=list(pool.map(lambda _:self.add(),range(3)))
        self.assertEqual(len({item['id'] for item in outputs}),1)
        self.assertEqual(study.lessons(self.db, result['project_id']), [outputs[0]])
        self.assertEqual(study.lessons(self.db,'other-project'),[])
        self.assertEqual(outputs[0]['source'],'demo_replay')
        second=self.add(change='Confirm the same checks are required.')
        self.assertEqual(second['previous'],outputs[0]['id'])
        self.assertEqual(len(study.lessons(self.db,result['project_id'])),2)
        self.assertNotIn('ticket',json.dumps(outputs))

    def test_delay_at_inspection_preserves_provider_measurement(self):
        self.start()
        state = self.q.snapshot()
        filename, = state['plan']['jobs']['a']['files']
        source = (self.team.project / 'reference' / filename).read_text()
        reply = dict(ticket=state['tasks']['a']['ticket'], files={filename: source})
        with patch.object(worker.providers, 'propose', return_value=reply):
            answer=worker.generate(self.q, state,'a',self.team.config,
                                   self.run/'proposals/a-1.json',profile='primary')
        last=self.q.snapshot()['events'][-1]['at']
        pending=study.report(self.run, now=last+970)['tasks']['a']
        self.assertEqual((pending['outcome'],pending['stage']),('OVERRUN','AWAITING_INSPECTION'))
        self.assertEqual(pending['provider_seconds'],answer['elapsed_seconds'])

    def test_failure_is_never_early_and_consumers_have_no_fake_elapsed_work(self):
        self.start()
        with patch.object(worker.providers, 'propose', side_effect=TimeoutError('ignored details')):
            with self.assertRaises(TimeoutError):
                worker.generate(self.q, self.q.snapshot(),'a',self.team.config,
                                self.run/'proposals/a-1.json',profile='primary')
        result=study.report(self.run)
        row=result['tasks']['a']
        self.assertEqual((row['outcome'],row['incident']),('FAILED','TIMEOUT'))
        self.assertNotIn('ignored details',json.dumps(result))
        child=result['tasks']['c']
        self.assertEqual((child['outcome'],child['actual_seconds'],child['blocked_by']),
                         ('BLOCKED',None,['a']))
        note=self.add(reason='The timeout was recorded. Root cause remains unknown.')
        self.assertEqual(note['observation']['incident'],'TIMEOUT')

    def test_lost_evidence_never_earns_a_finish_label_or_lesson(self):
        self.start()
        self.team.routed_review('a')
        for path in [self.run/'receipts/a-1.json',next((self.run/'turns').glob('*.json'))]:
            data=path.read_bytes()
            path.unlink()
            self.assertEqual(study.report(self.run)['tasks']['a']['outcome'],'UNVERIFIED')
            with self.assertRaises(ValueError):
                self.add()
            path.write_bytes(data)
        self.assertFalse(self.db.exists())
        self.assertEqual(self.add()['outcome'],'EARLY')

    def test_mission_early_only_after_successful_integration(self):
        self.start()
        self.team.routed_review('a')
        self.team.routed_review('b')
        manager.dispatch(self.run)
        self.team.routed_review('c')
        self.assertEqual(study.report(self.run)['overall']['outcome'],'IN_PROGRESS')
        self.q.join('quality')
        before=self.add('mission')
        self.assertEqual(before['outcome'],'EARLY')
        self.assertEqual(before['observation']['actual_seconds'],
                         study.report(self.run,now=2e9)['overall']['actual_seconds'])
        self.assertIsNone(before['module'])

    def test_unverified_submission_has_no_early_label(self):
        self.start(routed=False)
        self.team.submit('a')
        self.assertEqual(study.report(self.run)['tasks']['a']['outcome'],'REVIEW_PENDING')
        with self.assertRaises(ValueError):
            self.add()

    def test_corrupt_register_and_invalid_notes_are_rejected(self):
        self.start()
        self.team.routed_review('a')
        for key in NOTE:
            with self.assertRaises(ValueError):
                self.add(**{key:' '})
        with self.assertRaises(ValueError):
            study.record(self.run,self.run/'wrong.sqlite','a',**NOTE)
        self.assertFalse(self.db.exists())
        row=self.add()
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("update lessons set id='changed'")
        with self.assertRaises(ValueError):
            study.lessons(self.db,row['project_id'])
        with self.assertRaises(ValueError):
            self.add()

    def test_missing_register_is_not_a_new_empty_project(self):
        self.start()
        with self.assertRaises(sqlite3.Error):
            study.lessons(self.db,'project')
        self.assertFalse(self.db.exists())

    def test_inconsistent_clock_never_fabricates_an_early_finish(self):
        self.start()
        for when in [0,True,float('nan'),float('inf')]:
            with self.assertRaises(ValueError):
                study.report(self.run,now=when)
        with self.q.transaction() as (s,_):
            s['events'][-1]['at']=0
        with self.assertRaisesRegex(ValueError,'event clock'):
            study.report(self.run)

    def test_watch_and_note_commands(self):
        self.start()
        parser=ArgumentParser()
        study.add_cli(parser.add_subparsers())
        def call(*args):
            opt=parser.parse_args([str(v) for v in args])
            return opt.handler(opt)
        with patch.object(study.time,'sleep') as pause:
            observed=call('timing',self.run,'--count',2,'--interval',1)
            self.assertEqual(len(observed['observations']),2)
            pause.assert_called_once_with(1)
            with self.assertRaises(ValueError):
                call('timing',self.run,'--count',0)
        self.team.routed_review('a')
        args=[part for k,v in NOTE.items() for part in ('--'+k,v)]
        item=call('lesson',self.run,self.db,'a',*args)
        self.assertEqual(item['id'],self.add()['id'])

    def test_review_link_requires_the_same_mission_and_event(self):
        self.start()
        self.team.routed_review('a')
        first=self.add()
        self.team.routed_review('b')
        notes=study.report(self.run, register=self.db)['alerts']
        self.assertEqual({row['task']:row['lesson_ids'] for row in notes},
                         {'a':[first['id']], 'b':[]})
        self.assertNotIn(first['reason'],json.dumps(notes))

    def test_cancellation_is_not_early_completion(self):
        self.start()
        self.q.cancel()
        result=study.report(self.run)
        self.assertEqual(result['overall']['outcome'],'CANCELLED')
        self.assertTrue(all(v['outcome']=='CANCELLED' for v in result['tasks'].values()))
        with self.assertRaises(ValueError):
            self.add('mission')

    def test_budget_boundaries_are_inclusive(self):
        self.assertEqual([study._variance(x,[1,2]) for x in (59.9,60,120,120.1)],
                         ['EARLY','ON_TIME','ON_TIME','LATE'])

    def test_unrelated_register_remains_unchanged(self):
        self.start()
        self.team.routed_review('a')
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute('create table unrelated(value)')
        original=self.db.read_bytes()
        with self.assertRaisesRegex(ValueError,'separate lessons database'):
            self.add()
        self.assertEqual(self.db.read_bytes(), original)

    def test_late_submission_stays_visible_after_early_execution_and_review(self):
        self.start(routed=False)
        state = self.q.snapshot()
        task = state['tasks']['a']
        start = state['events'][0]['at']
        self.q.clock = lambda: start + 850
        self.q.pickup('a',task['builder'],task['ticket'],'editor')
        self.q.clock = lambda: start + 980
        filename, = state['plan']['jobs']['a']['files']
        source = (self.team.project / 'reference' / filename).read_text()
        handle = self.q.submit('a',dict(ticket=task['ticket'],files={filename:source}),worker='editor')
        self.q.clock = lambda: start + 990
        self.q.check('a','quality',handle)
        row = study.report(self.run,now=self.q.clock())['tasks']['a']
        self.assertEqual((row['outcome'], row['submit_delay_seconds'], row['review_delay_seconds'],
                          row['schedule_delay_seconds']), ('EARLY',20,0,20))
        with self.q.transaction() as (s,_):
            s['events'] = [e for e in s['events'] if e['action']!='PICKUP']
        with self.assertRaisesRegex(ValueError,'PICKUP'):
            study.report(self.run,now=self.q.clock())

    def test_direct_review_requires_consistent_worker_and_verdict(self):
        self.start(routed=False)
        self.team.verify('a')
        for action, field, value in [('CHECKED','status','FAIL'), ('CHECK','reviewer','editor'),
                                     ('SUBMIT','worker','editor')]:
            with self.q.transaction() as (s,_):
                event = next(e for e in s['events'] if e['action']==action)
                previous, event[field] = event[field], value
            with self.assertRaises(ValueError):
                self.add()
            with self.q.transaction() as (s,_):
                next(e for e in s['events'] if e['action']==action)[field] = previous
        self.assertFalse(self.db.exists())
        self.assertEqual(self.add()['outcome'],'EARLY')

    def test_joined_requires_explicit_integration_start(self):
        self.start()
        self.team.routed_review('a')
        self.team.routed_review('b')
        manager.dispatch(self.run)
        self.team.routed_review('c')
        self.q.join('quality')
        with self.q.transaction() as (s,_):
            s['events'] = [e for e in s['events'] if e['action']!='JOIN']
        with self.assertRaisesRegex(ValueError,'JOIN'):
            self.add('mission')
        self.assertFalse(self.db.exists())

    def test_live_followup_preserves_first_measurement_and_importable_project_id(self):
        from aura.routing import _label
        self.start(routed=False)
        state = self.q.snapshot()
        task = state['tasks']['a']
        start = state['events'][-1]['at']
        self.q.clock = lambda: start
        self.q.pickup('a', task['builder'], task['ticket'], 'editor')
        with patch.object(study.time, 'time', return_value=start+980):
            first = self.add()
        with patch.object(study.time, 'time', return_value=start+981):
            second = self.add()
        self.assertEqual(first, second)
        self.assertEqual(first['observation']['actual_seconds'], 980)
        self.assertTrue(_label(first['project_id']))
        self.assertEqual(len(study.lessons(self.db, first['project_id'])), 1)

    def test_unrouted_receipt_has_explicitly_weaker_binding(self):
        self.start(routed=False)
        state = self.q.snapshot()
        filename, = state['plan']['jobs']['a']['files']
        source = (self.team.project / 'reference' / filename).read_text()
        answer = dict(ticket=state['tasks']['a']['ticket'], files={filename:source})
        config = dict(kind='custom', model='offline', adapter='tests.pool_adapter:offline')
        with patch.object(worker.providers,'propose',return_value=answer):
            receipt = worker.generate(self.q,state,'a',config,self.run/'proposals/a-1.json')
        handle = self.q.submit('a',answer,worker='provider-a')
        self.q.check('a','quality',handle)
        row = study.report(self.run)['tasks']['a']
        self.assertEqual(row['provider_seconds'],receipt['elapsed_seconds'])
        self.assertEqual((row['receipt_binding'], row['receipt_id']), ('UNBOUND', None))
        self.assertEqual(self.add()['mode'],'FIXTURE')

    def test_operator_confirmation_is_not_live_provider_execution(self):
        from aura import dialogue
        from aura.queue import Queue
        self.start()
        self.run = self.team.root = self.run.parent/'operator-run'
        dialogue.begin(self.run,self.team.project)
        dialogue.respond(self.run,'yes')
        self.q = self.team.q = Queue(self.run/'run.db')
        self.team.routed_review('a')
        data = study.report(self.run)
        self.assertEqual((data['source'],data['mode']),('operator','FIXTURE'))
        self.assertEqual(data['tasks']['a']['receipt_binding'],'BOUND')
        self.assertEqual(self.add()['mode'],'FIXTURE')
