"""Scheduling tests on disposable local missions. Never call a provider."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura.__main__ import main
from aura.audit import _timeline, audit
from aura.dialogue import begin, read, respond
from aura.engineering import ROOT, load_project
from aura.manager import dispatch, overview
from aura.queue import Queue


PROJECT = ROOT/'examples/recovery'
SAVED = ROOT/'evidence/recovery-study/trial/positive'


class Runtime(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory()))
        self.run = self.base/'team run'
        self.db = self.run/'run.db'
        self.q = Queue(self.db)
        begin(self.run,PROJECT)

    def start(self):
        respond(self.run,'yes',attempt_limit=2,fixture=True)
        return self.q.snapshot()['tasks']['a']['ticket']

    def test_prepublication_loss_keeps_agreed_limit(self):
        link = os.link
        def lose_database(source,dest):
            if Path(dest)==self.db:
                raise InterruptedError
            link(source,dest)
        with patch('os.link',side_effect=lose_database), self.assertRaises(InterruptedError):
            self.start()
        self.assertFalse(self.db.exists())
        self.assertFalse((self.run/'run.identity.json').exists())
        with self.assertRaisesRegex(ValueError,'attempt budget'):
            respond(self.run,'yes',attempt_limit=3)
        respond(self.run,'yes')
        self.assertEqual(self.q.snapshot()['attempt_limit'],2)

    def test_identity_write_loss_can_only_resume_before_first_claim(self):
        link = os.link
        identity=self.run/'run.identity.json'
        def lose_identity(source,dest):
            if Path(dest)==identity:
                raise InterruptedError
            link(source,dest)
        with patch('os.link',side_effect=lose_identity), self.assertRaises(InterruptedError):
            self.start()
        self.assertTrue(self.db.is_file())
        self.assertFalse(identity.exists())
        view=dispatch(self.run)
        self.assertEqual(read(identity)['id'],view['mission'])
        identity.unlink()
        with self.assertRaisesRegex(ValueError,'identity'):
            dispatch(self.run)
        self.assertFalse(identity.exists())

    def test_standalone_queue_cannot_replace_managed_run(self):
        standalone = load_project(PROJECT)
        with self.assertRaisesRegex(ValueError,'managed mission'):
            self.q.create(standalone)
        self.start()
        self.db.rename(self.base/'retained')
        with self.assertRaisesRegex(ValueError,'managed mission'):
            self.q.create(standalone)
        tmp=self.base/'scratch.db'
        Queue(tmp).create(standalone)
        tmp.rename(self.db)
        with self.assertRaisesRegex(ValueError,'managed mission'):
            self.q.snapshot()

    def test_concurrent_consumers_and_wrong_completion(self):
        ticket=self.start()
        def take(n):
            try:
                return self.q.pickup('a','engineer-a',ticket,'consumer'+str(n))
            except ValueError as exc:
                self.assertIn('already picked up',str(exc))
        with ThreadPoolExecutor(6) as pool:
            results=list(pool.map(take,range(12)))
        winner,=[r for r in results if r]
        a=winner['worker']
        original=self.q.snapshot()
        c=original['tasks']['c']
        with self.assertRaisesRegex(ValueError,'occupied'):
            self.q.pickup('c','engineer-c',c['ticket'],a.upper())
        for worker in (None,'different'):
            with self.assertRaisesRegex(ValueError,'wrong worker'):
                self.q.submit('a',dict(ticket=ticket,files={'build_log.py':'a=1'}),worker=worker)
            with self.assertRaisesRegex(ValueError,'stale build failure'):
                self.q.fail_build('a','engineer-a',ticket,'TIMEOUT',worker=worker)
        self.assertEqual(self.q.snapshot(),original)

    def test_expiry_at_boundary_does_not_extend_or_reset_attempts(self):
        ticket=self.start()
        original=self.q.snapshot()['tasks']['a']['until']
        self.q.clock=lambda:original-1
        self.assertEqual(self.q.pickup('a','engineer-a',ticket,'p',seconds=3600)['until'],original)
        self.q.clock=lambda:original
        with self.assertRaises(ValueError):
            self.q.submit('a',dict(ticket=ticket,files={'build_log.py':'x=0'}),worker='p')
        second=self.q.claim('a','engineer-a',seconds=1)['ticket']
        self.assertNotEqual(ticket,second)
        with self.assertRaisesRegex(ValueError,'stale'):
            self.q.pickup('a','engineer-a',ticket,'p')
        self.q.pickup('a','engineer-a',second,'replacement')
        self.q.clock=lambda:original+1
        self.assertEqual(self.q.snapshot()['tasks']['a']['state'],'BLOCKED')

    def test_roles_and_single_verifier_slot(self):
        ticket=self.start()
        with self.assertRaisesRegex(ValueError,'reviewer'):
            self.q.pickup('a','engineer-a',ticket,'QualiTy')
        def submit(name):
            t=self.q.snapshot()['tasks'][name]
            filename,=self.q.snapshot()['plan']['jobs'][name]['files']
            return self.q.submit(name,dict(ticket=t['ticket'],files={filename:'x=1'}))
        a=submit('a')
        c=submit('c')
        with patch('aura.queue.verify',side_effect=InterruptedError), self.assertRaises(InterruptedError):
            self.q.check('a','quality',a)
        with self.assertRaisesRegex(ValueError,'occupied'):
            self.q.check('c','quality',c)
        self.assertEqual(self.q.snapshot()['tasks']['c']['state'],'SUBMITTED')

    def test_pickup_cli_and_wait_reasons(self):
        ticket=self.start()
        buf=StringIO()
        with redirect_stdout(buf):
            main(['pickup',str(self.run),'a','--builder','engineer-a','--worker','proc',
                  '--ticket',ticket,'--seconds','60'])
        self.assertEqual(json.loads(buf.getvalue())['worker'],'proc')
        current=overview(self.q.snapshot())
        self.assertEqual(current['slots'],dict(cap=2,occupied=2,free=0))
        self.assertEqual([t['wait_reason'] for t in current['tasks'].values()],
                         ['WORKER','DEPENDENCY','PICKUP'])
        self.assertEqual(current['progress'],dict(verified=0,total=3,expirations=0))
        reply=self.base/'response.json'
        reply.write_text(json.dumps(dict(ticket=ticket,files={'build_log.py':'x=1'})))
        with self.assertRaises(ValueError):
            main(['submit',str(self.run),'a',str(reply)])
        with redirect_stdout(StringIO()):
            main(['submit',str(self.run),'a',str(reply),'--worker','proc'])
        self.assertEqual(overview(self.q.snapshot())['tasks']['a']['wait_reason'],'VERIFICATION')

    def test_capacity_vs_dependencies(self):
        folder=self.base/'one'
        begin(folder,PROJECT,cap=1)
        status=respond(folder,'yes',fixture=True)
        self.assertEqual(status['tasks']['c']['wait_reason'],'CAPACITY')
        self.assertEqual(status['tasks']['b']['wait_reason'],'DEPENDENCY')
        self.assertEqual(status['dispatchable'],[])
        self.assertEqual(status['eligible'],['c'])


class Timeline(unittest.TestCase):
    def test_positive_and_negative_are_distinct(self):
        self.assertEqual(audit(PROJECT,SAVED)['consistency'],'PASS')
        with self.assertRaisesRegex(ValueError,'incomplete mission'):
            audit(PROJECT,SAVED.parent/'negative')

    def test_inconsistent_receipts_and_preapproval_work(self):
        for case in ('start','duplicate','alias','timestamp','reuse','missing','deadline','checks','dependency'):
            with self.subTest(case=case):
                data=read(SAVED/'evidence.json')
                ev=data['events']
                pick=[e for e in ev if e['action']=='PICKUP']
                claims=[e for e in ev if e['action']=='CLAIM']
                expiry=next(e for e in ev if e['action']=='EXPIRED')
                if case=='start': ev[0]['at']-=1
                if case=='duplicate': pick[0]['worker']=pick[1]['worker']
                if case=='alias': pick[0]['worker']='quality'
                if case=='timestamp': expiry['at']=pick[0]['at']
                if case=='reuse': claims[0]['ticket']=pick[0]['ticket']=claims[2]['ticket']
                if case=='missing': ev.remove(pick[-1])
                if case=='deadline': pick[0]['until']=expiry['at']+1
                if case=='checks': data['tasks']['b']['checks']=2
                if case=='dependency':
                    target=next(e for e in ev if e['action']=='CHECKED' and e['task']=='a')
                    ev.remove(claims[-1])
                    claims[-1]['at']=target['at']
                    ev.insert(ev.index(target),claims[-1])
                with self.assertRaises(ValueError):
                    _timeline(data,SAVED)

    def test_third_verification_attempt_is_over_budget(self):
        data=read(SAVED/'evidence.json')
        events=data['events']
        check=next(e for e in events if e['action']=='CHECK' and e['task']=='b')
        i=events.index(check)
        start=check['at']
        for event in events[i:]:
            event['at']+=360
        data['tasks']['b']['checks']=3
        data['join_until']+=360
        events[i:i]=[record for n in (0,1) for record in
                     (dict(check,at=start+180*n),dict(action='EXPIRED',stage='CHECKING',
                                                    task='b',attempt=1,at=start+180*(n+1)))]
        with self.assertRaisesRegex(ValueError,'verification budget'):
            _timeline(data,SAVED)
