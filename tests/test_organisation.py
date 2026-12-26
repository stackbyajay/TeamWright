from collections import Counter
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura.__main__ import main
from aura.engineering import ROOT
from aura.dialogue import respond
from aura.manager import dispatch, export, follow, initialise, overview
from aura.organisation import assemble, reports
from aura.queue import Queue
from tests.test_queue import mission
from tests.test_engineering import proposal


class Teams(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.run = Path(d.name)
        self.q = Queue(self.run/'run.db')

    def make(self, two=False, cap=2, final=None):
        plan = mission(two)
        project=self.run/'project'
        for folder in ('base','public','private'):
            (project/folder).mkdir(parents=True)
        tasks=[]
        for key,job in plan['jobs'].items():
            file,code=next(iter(job['files'].items()))
            tasks.append(dict(id=key,module=file[:-3],needs=job['needs']))
            (project/'base'/file).write_text(code)
            (project/('brief_'+file[:-3]+'.md')).write_text(job['brief'])
            for kind in ('public','private'):
                for name,test in job[kind].items():
                    (project/kind/name).write_text(test)
        (project/'private/test_integrated.py').write_text(final or next(iter(plan['final'].values())))
        (project/'mission.json').write_text(json.dumps(dict(goal=plan['goal'],tasks=tasks)))
        (project/'scope.json').write_text(json.dumps(dict(outcome=plan['goal'],acceptance=['Double inputs'],
            constraints=['Local integers'],questions={},work_minutes={k:[1,2] for k in plan['jobs']},
            review_minutes=[1,2],integration_minutes=[1,2])))
        initialise(self.run,project,cap)
        with patch('aura.manager.dispatch'):
            respond(self.run,'yes')

    def submit(self,good=True):
        ticket = self.q.snapshot()['tasks']['a']['ticket']
        p = proposal() if good else proposal('def double(x):return 6')
        return self.q.submit('a',dict(p,ticket=ticket))

    def test_organisation_bounds(self):
        for n in range(1,13):
            jobs = [f't{i}' for i in range(n)]
            team = assemble(jobs)
            people = team['people']
            self.assertEqual(set(team['assignments']),set(jobs))
            reports_to = Counter(p['manager'] for p in people.values())
            self.assertLessEqual(max(reports_to.values()),3)
            for member in people:
                chain=[]
                while member:
                    self.assertNotIn(member,chain)
                    chain.append(member)
                    member = people[member]['manager']
                self.assertLessEqual(len(chain),5)
                self.assertEqual(chain[-1],'chief')
        for bad in ([],list(range(13))):
            with self.assertRaises(ValueError):
                assemble(bad)

    def test_recursive_followup(self):
        jobs = list('abcdefghijk')
        s = dict(plan={'organisation':assemble(jobs)},tasks={
            k:dict(state={'a':'BLOCKED','b':'VERIFIED'}.get(k,'BUILDING')) for k in jobs})
        out = reports(s)
        self.assertEqual(out['chief'],dict(verified=1,total=11,blockers=['a']))
        self.assertEqual(out['engineering-1-1']['blockers'],['a'])
        self.assertEqual(out['engineering-2']['blockers'],[])

    def test_wrong_roles(self):
        self.make()
        with self.assertRaises(ValueError):
            self.q.claim('a','quality')
        dispatch(self.run)
        cid = self.submit()
        with self.assertRaises(ValueError):
            self.q.check('a','programme',cid)
        self.q.check('a','quality',cid)
        with self.assertRaises(ValueError):
            self.q.join('chief')

    def test_bad_team(self):
        p = mission()
        p['organisation'] = assemble(p['jobs'])
        p['organisation']['assignments']['a']['reviewer']='engineer-a'
        with self.assertRaises(ValueError):
            self.q.create(p)

    def test_resume(self):
        self.make()
        dispatch(self.run)
        file = self.run/'outbox/a-1.json'
        data = file.read_bytes()
        file.unlink()
        dispatch(self.run)
        self.assertEqual(file.read_bytes(),data)
        self.assertEqual(self.q.snapshot()['tasks']['a']['attempt'],1)
        file.write_text('{}')
        with self.assertRaises(ValueError):
            dispatch(self.run)

    def test_reserve_one_review(self):
        self.make(True,2)
        self.q.claim('a','engineer-a')
        self.submit()
        self.assertEqual(dispatch(self.run)['tasks']['b']['state'],'BUILDING')

    def test_reserve_full(self):
        self.make(True,1)
        dispatch(self.run)
        self.submit()
        self.assertEqual(dispatch(self.run)['tasks']['b']['state'],'QUEUED')

    def test_rework_omits_private(self):
        self.make()
        dispatch(self.run)
        self.q.check('a','quality',self.submit(False))
        dispatch(self.run)
        data = (self.run/'outbox/a-2.json').read_text()
        self.assertIn('Prior attempt', data)
        self.assertNotIn('double(7)', data)

    def test_no_early_export(self):
        self.make()
        with self.assertRaises(ValueError):
            export(self.run)

    def test_export_bytes(self):
        self.make()
        dispatch(self.run)
        t = self.q.snapshot()['tasks']['a']['ticket']
        p = proposal('def double(x):\n    return 2*x\n')
        self.q.check('a','quality',self.q.submit('a',dict(p,ticket=t)))
        self.q.join('quality')
        export(self.run)
        folder = self.run/'candidate'
        extra = folder/'stale.py'
        extra.write_text('pass')
        with self.assertRaises(ValueError):
            export(self.run)
        extra.unlink()
        target = folder/'total.py'
        target.write_bytes(target.read_bytes().replace(b'\n',b'\r\n'))
        with self.assertRaises(ValueError):
            export(self.run)

    def test_follow_is_bounded(self):
        self.make()
        with patch('aura.manager.sleep') as sleep:
            self.assertEqual(len(list(follow(self.run,3))),1)
            self.assertEqual(sleep.call_count,2)
        self.submit()
        results = list(follow(self.run,4))
        self.assertEqual(len(results),1)
        self.assertEqual(results[0]['tasks']['a']['owner'],'quality')

    def test_cli_demo_single_slot(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['demo',str(self.run),'--cap','1']),0)
        self.assertEqual(json.loads(out.getvalue())['state'],'READY_FOR_REVIEW')
        self.assertTrue((self.run/'evidence.json').exists())

    def test_cli_ollama_is_proposal_only(self):
        initialise(self.run,ROOT/'examples/pcm')
        respond(self.run,'yes')
        dispatch(self.run)
        with redirect_stdout(io.StringIO()),patch('aura.__main__.propose', return_value=proposal()):
            main(['ollama',str(self.run),'size','--model','stub'])
        self.assertEqual(overview(self.q.snapshot())['tasks']['size']['state'],'BUILDING')

    def test_conflict_does_not_starve_sibling(self):
        self.make(two=True)
        (self.run/'outbox').mkdir()
        (self.run/'outbox/a-1.json').write_text('partial')
        with self.assertRaisesRegex(ValueError,'a:'):
            dispatch(self.run)
        self.assertTrue((self.run/'outbox/b-1.json').exists())

    def test_parallel_republication(self):
        from concurrent.futures import ThreadPoolExecutor
        self.make(two=True)
        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(len(list(pool.map(dispatch,[self.run]*12))),12)
        for t in self.q.snapshot()['tasks'].values():
            self.assertEqual(t['attempt'],1)

    def test_integration_blocker_reaches_programme(self):
        self.make(final='pass')
        dispatch(self.run)
        self.q.check('a','quality',self.submit())
        self.q.join('quality')
        report = overview(self.q.snapshot())
        self.assertEqual(report['state'],'BLOCKED')
        self.assertEqual(report['next_owner'],'quality')
        self.assertEqual(report['integration_reason'],'integrated')


class RetryPolicy(unittest.TestCase):
    setUp = Teams.setUp
    make = Teams.make

    def attempt(self,source):
        ticket=self.q.snapshot()['tasks']['a']['ticket']
        handle=self.q.submit('a',dict(proposal(source),ticket=ticket))
        return self.q.check('a','quality',handle)

    def test_alternative_then_escalation_releases_slot(self):
        self.make(two=True,cap=1)
        dispatch(self.run)
        source='def double(x): return 42'
        self.assertEqual(self.attempt(source)['status'],'FAIL')
        first=dispatch(self.run)
        self.assertEqual(first['tasks']['a']['repair']['next_action'],'REBUILD_FROM_CONTRACT')
        retry=json.loads((self.run/'outbox/a-2.json').read_text())
        self.assertEqual(retry['files'],{'total.py':source})
        self.assertIn('REBUILD_FROM_CONTRACT',retry['brief'])
        self.assertNotIn('double(7)',str(retry))
        self.assertEqual(self.attempt('# retry\n'+source)['status'],'FAIL')
        second=dispatch(self.run)
        self.assertEqual(second['tasks']['a']['state'],'BLOCKED')
        self.assertEqual(second['tasks']['a']['repair']['next_action'],'ESCALATE')
        self.assertEqual(second['tasks']['a']['repair']['change']['kind'],'COSMETIC')
        self.assertFalse((self.run/'outbox/a-3.json').exists())
        self.assertEqual(second['tasks']['b']['state'],'BUILDING')

    def test_held_out_failure_does_not_supply_private_details(self):
        self.make()
        dispatch(self.run)
        self.assertEqual(self.attempt('def double(x): return 6')['status'],'FAIL')
        report=dispatch(self.run)
        self.assertEqual(report['tasks']['a']['repair']['next_action'],'RECHECK_CONTRACT')
        self.assertNotIn('double(7)',(self.run/'outbox/a-2.json').read_text())
        self.assertEqual(self.attempt('def double(x): return x*2')['status'],'PASS')
        self.assertTrue(dispatch(self.run)['join_ready'])

    def test_repeated_public_only_fix_exhausts_automatic_retry(self):
        self.make()
        for _ in range(2):
            dispatch(self.run)
            self.attempt('def double(x): return 6')
        result=dispatch(self.run)
        self.assertEqual(result['state'],'BLOCKED')
        self.assertEqual(result['tasks']['a']['repair']['change']['kind'],'IDENTICAL')
        self.assertNotIn('double(7)',str(result['tasks']['a']['repair']))
