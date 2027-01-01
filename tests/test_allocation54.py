"""Policy, replanning and real queue controls. All onboarding here is simulated."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
import unittest
from unittest.mock import patch

from aura import allocate, design, dialogue, onboarding, providers, routing, worker, workforce
from aura.engineering import digest
from tests import test_workforce50 as fixture
from tools.delegation_study54 import study


class Recovery(unittest.TestCase):
    def test_two_employees_failure_isolation_new_consent_and_reassignment(self):
        result = study()
        before, after = result['initial'], result['revised']
        self.assertEqual((before['state'], after['state']), ('BLOCKED','READY_FOR_REVIEW'))
        self.assertEqual(before['cases'][0]['alternatives'], ['second'])
        self.assertEqual(before['recovered'], ['b'])
        self.assertEqual(before['policy']['tasks']['a']['selected'], 'primary')
        self.assertEqual(after['policy']['tasks']['a']['selected'], 'second')
        self.assertEqual(after['policy']['tasks']['a']['candidates']['primary']['reviews'],
                         {'passed':0,'failed':1})
        self.assertEqual(after['policy']['tasks']['c']['candidates']['primary']['reviews']['failed'], 0)
        self.assertEqual(after['integration'],'PASS')
        self.assertTrue(result['original_unchanged'] and result['fresh_confirmation'])
        self.assertEqual(after['approval_source'],'demo_replay')


class Allocation(unittest.TestCase):
    def setUp(self):
        self.case = fixture.Workforce()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        self.spec = dialogue.read(fixture.SOURCE/'design.json')
        self.spec['routing'] = dict(needs={c['module']:['counting'] for c in self.spec['contracts']})
        self.add('second',dict(self.case.config,model='alternative'))

    def add(self, name, config, *, skills=('counting',), induct=True):
        with workforce.connection(self.case.store,write=True) as db:
            workforce.enrol(db,fixture.PROJECT,name,routing.describe(config,list(skills)))
        if induct:
            with patch.object(providers,'lead',return_value=({'answers':['passing','2']},config['model'])):
                r=onboarding.check(self.case.store,fixture.PROJECT,name,config,approved=True)
                self.assertEqual(r['status'],'PASS')

    def make(self, **settings):
        with workforce.connection(self.case.store) as db:
            return allocate.prepare(db, fixture.PROJECT, self.spec, settings=settings)

    def plan(self, **settings):
        return design.preview(self.make(**settings))['recommendation']

    def test_scope_frozen_and_blocked_if_all_unavailable(self):
        plan=self.plan(unavailable=['primary'])
        self.assertEqual(plan['management']['active_members'],['second'])
        self.assertEqual(plan['management']['standby'],[])
        self.assertEqual(plan['management']['unavailable'],['primary'])
        blocked=design.preview(self.make(unavailable=['second','primary']))
        self.assertEqual(blocked['status'],'NEEDS_REVISION')
        self.assertFalse(blocked['recommendation']['routing']['assignments'])
        self.assertIsNone(blocked['recommendation']['delegation']['estimated_micro_usd'])
        self.assertIn('UNAVAILABLE',blocked['recommendation']['blockers'][0])

    def test_no_credential_or_history_can_grant_induction_or_missing_skills(self):
        self.add('hosted',dict(kind='openai',model='gemini-3.5-flash-lite',key_env='UNUSED'))
        self.add('noexam',dict(self.case.config,model='awaiting'),induct=False)
        self.add('other',dict(self.case.config,model='unrelated'),skills=['report'])
        plan=self.plan()
        for row in plan['delegation']['tasks'].values():
            candidates=row['candidates']
            for name,why in [('hosted','HOSTED_DISABLED'),('noexam','INDUCTION_REQUIRED'),
                             ('other','SKILL_GAP')]:
                self.assertIn(why,candidates[name]['excluded'])
                self.assertNotIn(name,row['preference'])
        self.assertNotIn('UNUSED',json.dumps(plan))
        self.assertFalse(plan['delegation']['hosted_enabled'])

    def test_cost_is_comparable_only_and_never_permits_spending(self):
        p=self.plan(estimated_micro_usd={'primary':6,'second':1})
        tasks=p['delegation']['tasks']
        self.assertEqual([tasks[k]['selected'] for k in 'abc'],['second','primary','second'])
        self.assertEqual(p['delegation']['estimated_micro_usd'],8)
        self.assertTrue(p['delegation']['approval_required'])
        self.assertEqual(p['delegation']['automatic_retries'],0)
        self.assertIsNone(self.plan()['delegation']['estimated_micro_usd'])
        for costs in ({'primary':1},{'primary':True,'second':1},{'second':-1,'primary':0}):
            with self.assertRaises(ValueError):
                self.make(estimated_micro_usd=costs)

    def test_design_drift_or_stale_statistics_cannot_be_accepted(self):
        prepared=self.make()
        report=design.preview(prepared)['forecast']
        with workforce.gate(report):
            pass
        altered=deepcopy(prepared)
        altered['delegation']['settings']['unavailable']=['primary']
        with self.assertRaises(ValueError):
            design.preview(altered)
        with patch.object(allocate,'_performance',return_value={'build_log':{'primary':{'passed':1,'failed':0}}}):
            with self.assertRaisesRegex(ValueError,'history changed'), workforce.gate(report):
                pass
        with self.assertRaises(ValueError):
            design.design(dict(self.spec,delegation=prepared['delegation']))

    def test_capacity_cannot_restore_excluded_or_over_budget_option(self):
        settings={'estimated_micro_usd':{'primary':0,'second':2}}
        self.spec['limits']['total_output_tokens']=768
        self.spec['capacity']=dict(max_parallel_calls=2,reserve_ms=1,
            demand={m:dict(prompt_tokens=15,output_tokens=250) for m in self.spec['routing']['needs']},
            profiles={n:dict(fingerprint=digest(dict(self.case.config,model=model)),source='fixture',
                startup_ms=1,prompt_milli_tps=1000,output_milli_tps=1000,timeout_seconds=60,
                max_output_tokens=lim) for n,model,lim in (
                    ('primary','first',512),('second','alternative',256))})
        plan=self.plan(**settings)
        self.assertFalse(plan['blockers'])
        self.assertTrue(plan['delegation']['tasks']['a']['budget_adjusted'])
        self.assertEqual(plan['compute']['output_ceiling'],768)
        for k,row in plan['delegation']['tasks'].items():
            self.assertEqual((row['selected'],row['alternatives']),('second',[]))
            self.assertEqual(plan['capacity']['tasks'][k]['profile'],'second')
        self.assertEqual(plan['delegation']['estimated_micro_usd'],6)
        self.assertTrue(self.plan(unavailable=['second'],**settings)['blockers'])
        self.assertTrue(all(set(v['comparisons'])=={'primary'} for v in
                            self.plan(unavailable=['second'],**settings)['capacity']['tasks'].values()))

    def test_no_benchmark_credit_for_complex_or_unpinned_assignments(self):
        for kw in ({'isolated_functions':['build_log']},{'unavailable':['absent']},
                   {'configuration':{'primary':'0'*64}},{'free':True}):
            with self.assertRaises(ValueError):
                self.make(**kw)
        for row in self.plan()['delegation']['tasks'].values():
            self.assertEqual(row['complexity'],'complex')
            self.assertTrue(all(c['benchmark']['planned']==0 for c in row['candidates'].values()))

    def test_cli_builds_a_design_without_side_effects(self):
        spec=self.case.home/'design.json'
        spec.write_text(json.dumps(self.spec))
        out=io.StringIO()
        with redirect_stdout(out):
            allocate.main([str(self.case.store),fixture.PROJECT,str(spec)])
        self.assertEqual(json.loads(out.getvalue()),self.make())
        self.assertFalse(list(self.case.home.rglob('run.db')))

    def test_no_remote_or_keyed_adapter_at_pickup(self):
        local=dict(kind='ollama',model='local')
        for config,allow in [(local,True),(self.case.config,True),
                (dict(local,endpoint='https://host.example.org/api/chat'),False),
                (dict(local,key_env='UNUSED'),False),
                (dict(self.case.config,key_env='UNUSED'),False),
                (dict(self.case.config,endpoint='http://127.0.0.1:12345/'),False)]:
            route=routing.describe(config,[])
            route.update(profile='primary')
            plan=dict(delegation={},routing=dict(assignments={'a':route}))
            state=dict(plan=dict(scope=dict(recommendation=plan)))
            if allow:
                self.assertEqual(worker.check_route(state,'a','primary',config),route)
            else:
                with self.assertRaises(ValueError):
                    worker.check_route(state,'a','primary',config)

    def test_unmeasured_winner_never_inherits_runner_up_latency(self):
        spec=self.make()
        spec['capacity']=dict(max_parallel_calls=2,reserve_ms=3,
            demand={m:dict(prompt_tokens=15,output_tokens=25) for m in self.spec['routing']['needs']},
            profiles={'second':dict(fingerprint=spec['routing']['profiles']['second']['fingerprint'],
                source='fixture',startup_ms=1,prompt_milli_tps=1000,output_milli_tps=1000,
                timeout_seconds=60,max_output_tokens=256)})
        # Simulate an observed project result in the ranking unit only.
        policy=spec['delegation']
        policy['performance']={'build_log':{'primary':{'passed':1,'failed':0}}}
        policy['seal']=digest({k:v for k,v in policy.items() if k!='seal'})
        fit=design.design(spec)['recommendation']['capacity']['tasks']['a']
        self.assertEqual(fit['profile'],'primary')
        self.assertEqual(fit['source'],'unmeasured')
        self.assertNotIn('startup_ms',fit)
        self.assertNotIn('feasible_output_tokens',fit)

    def test_block_fixture_and_live_mixture(self):
        self.add('local',dict(kind='ollama',model='small'))
        with self.assertRaisesRegex(ValueError,'separate'):
            self.make()


class HistoricalSignal(unittest.TestCase):
    def test_confirmed_matching_evidence_helps_only_the_declared_task(self):
        case=fixture.Workforce()
        self.addCleanup(case.doCleanups)
        case.setUp()
        config=dict(kind='ollama',model='small')
        with workforce.connection(case.store,write=True) as db:
            workforce.enrol(db,fixture.PROJECT,'primary',routing.describe(config,['counting']),previous=case.member['id'])
            for name in ('a1','z1'):
                c=dict(config,model=name)
                workforce.enrol(db,fixture.PROJECT,name,routing.describe(c,['counting']))
        for name in ('a1','z1'):
            with patch.object(providers,'lead',return_value=({'answers':['passing','2']}, name)):
                self.assertEqual(onboarding.check(case.store,fixture.PROJECT,name,
                    dict(config,model=name),approved=True)['status'],'PASS')
        spec=dialogue.read(fixture.SOURCE/'design.json')
        spec['routing']=dict(needs={c['module']:['counting'] for c in spec['contracts']})
        next(c for c in spec['contracts'] if c['module']=='build_log')['risk']='standard'
        row=dict(configuration='1'*64,profile=digest(dict(config,model='z1')),model='z1',
                 provider='ollama',task='python-functions',record='3'*64,
                 verdict='SUPERVISED_TRIAL_ONLY',solved=22,planned=25)
        def choose(pins, evidence):
            settings=dict(isolated_functions=['build_log'],configuration=pins)
            with patch('aura.route_history.history',return_value=evidence), workforce.connection(case.store) as db:
                out=allocate.prepare(db,fixture.PROJECT,spec,registry='fixture',settings=settings)
                return design.preview(out)['recommendation']
        self.assertEqual(choose({},[row])['management']['assigned']['a'],'a1')
        good=choose({'z1':'1'*64},[row])
        self.assertEqual(good['management']['assigned']['a'],'z1')
        self.assertEqual(good['routing']['assignments']['a']['mode'],'TRIAL')
        self.assertEqual(good['delegation']['tasks']['c']['candidates']['z1']['benchmark']['planned'],0)
        held=choose({'z1':'1'*64},[row,dict(row,record='4'*64,verdict='HOLD',solved=0)])
        self.assertEqual(held['management']['assigned']['a'],'a1')
        self.assertEqual(held['delegation']['tasks']['a']['alternatives'],[])
        with self.assertRaises(ValueError):
            choose({'a1':'1'*64},[row])
