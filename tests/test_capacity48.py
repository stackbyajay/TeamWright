"""Planning, profile limits and confirmation. All measurements are local inputs."""
import copy
from fractions import Fraction
import json
from pathlib import Path
import random
import shutil
import tempfile
import math
import unittest
from unittest.mock import patch

from aura import capacity, design, dialogue, providers, routing, worker
from aura.engineering import digest
from aura.queue import Queue
from tests.test_routing47 import issued
from tools.check_supervision47 import setup

ROOT=Path(__file__).resolve().parents[1]


def sample():
    return dialogue.read(ROOT/'docs/capacity/vibration.json')


def settings(**overrides):
    record = sample()['capacity']['profiles']['local_coder']
    for key in ('observation_id','evidence'):
        record.pop(key)
    record.update(source='estimate',startup_ms=1000,prompt_milli_tps=100000,output_milli_tps=2000)
    return dict(record, **overrides)


def sized():
    spec=sample()
    spec['capacity']['profiles']['local_coder']=settings()
    return spec


class Capacity(unittest.TestCase):
    def test_prior_evidence_is_a_blocked_draft(self):
        with patch.object(providers,'_request',side_effect=AssertionError):
            spec=sample()
            original=copy.deepcopy(spec)
            result=design.preview(spec)
        self.assertEqual(spec,original)
        self.assertEqual(result['status'],'NEEDS_REVISION')
        records=result['recommendation']['capacity']['tasks']
        self.assertEqual(records['b']['forecast_ms'],409009)
        self.assertEqual(result['forecast']['work']['b']['build_minutes'],[7,12])
        row=records['a']['comparisons']['local_coder']
        self.assertEqual((row['forecast_ms'],row['feasible_output_tokens']),(2085496,110))
        self.assertEqual([k for k,v in records.items() if v['status']=='NO_FIT'],list('acd'))
        self.assertFalse(result['dispatched'])

    def test_changed_observations_are_not_measured_evidence(self):
        for field,value in [('startup_ms',0),('output_milli_tps',27000),('evidence','f'*64),
                            ('observation_id','x'),('max_output_tokens',600)]:
            spec=sample()
            spec['capacity']['profiles']['local_coder'][field]=value
            with self.assertRaisesRegex(ValueError,'measured capacity'):
                design.preview(spec)

    def test_no_automatic_promotion_for_fast_provider(self):
        rec=design.preview(sized())['recommendation']
        self.assertEqual(rec['selected']['cap'],1)
        self.assertTrue(all(x['mode']=='TRIAL' for x in rec['routing']['assignments'].values()))
        self.assertFalse(design.preview(sized())['dispatched'])

    def test_legacy_plan_still_reproduces(self):
        spec=sample()
        del spec['capacity']
        rec=design.preview(spec)['recommendation']
        self.assertNotIn('capacity',rec)
        self.assertEqual(rec['selected']['cap'],2)
        self.assertEqual(rec['selected']['high'],68)

    def test_default_block_if_no_profile_observation_or_estimate(self):
        spec=sized()
        spec['capacity']['profiles'].clear()
        result=design.preview(spec)
        self.assertEqual(result['status'],'NEEDS_REVISION')
        self.assertTrue(all('NO_MEASUREMENT' in x for x in result['recommendation']['blockers']))

    def test_invalid_limits_fail_before_drafting(self):
        for field,value in [('output_milli_tps',True),('prompt_milli_tps',0),('startup_ms',-1),
                            ('timeout_seconds',0.01),('max_output_tokens',False),('source','fixture'),
                            ('fingerprint','f'*64),('other',1)]:
            spec=sized()
            spec['capacity']['profiles']['local_coder'][field]=value
            with self.subTest(field=field), self.assertRaises(ValueError):
                design.preview(spec)

    def test_policy_requires_complete_demand(self):
        for change in ('demand','profiles','reserve_ms','max_parallel_calls'):
            spec=sized()
            spec['capacity'][change]={'demand':{},'profiles':{'bogus':None},
                                     'reserve_ms':True,'max_parallel_calls':5}[change]
            with self.assertRaises(ValueError):
                design.preview(spec)
        spec=sized()
        del spec['routing']
        with self.assertRaises(ValueError):
            design.preview(spec)

    def test_deadline_is_exclusive(self):
        profile=settings(startup_ms=0,prompt_milli_tps=1000,output_milli_tps=1000)
        demand=dict(prompt_tokens=1,output_tokens=1)
        limits=dict(tokens_per_call=2,seconds_per_call=3)
        self.assertEqual(capacity.cost(profile,demand,limits,999)['status'],'FIT')
        edge=capacity.cost(profile,demand,limits,1000)
        self.assertEqual((edge['status'],edge['feasible_output_tokens']),('TIME_LIMIT',0))

    def test_independent_integer_arithmetic(self):
        rng=random.Random(48)
        profile=settings()
        for _ in range(1200):
            x,y=rng.randint(1,5000),rng.randint(1,2000)
            rate1,rate2=rng.randint(1,70000),rng.randint(1,12000)
            profile.update(prompt_milli_tps=rate1,output_milli_tps=rate2)
            got=capacity.cost(profile,dict(prompt_tokens=x,output_tokens=y),
                              dict(seconds_per_call=400,tokens_per_call=512),200)
            total=1200+math.ceil(Fraction(x*10**6,rate1))+math.ceil(Fraction(y*10**6,rate2))
            self.assertEqual(got['forecast_ms'],total)
            self.assertEqual(got['status']=='FIT',y<=512 and total<400000)

    def test_slot_ceiling_cannot_be_raised_by_cli(self):
        spec=sized()
        result=design.preview(spec,cap=4,budget=70)
        self.assertEqual(result['status'],'NEEDS_REVISION')
        self.assertEqual([r['cap'] for r in result['recommendation']['options']],[1])

    def test_each_provider_cap_is_charged_once(self):
        spec=sized()
        spec['capacity']['profiles']['local_coder'].update(max_output_tokens=60,timeout_seconds=100)
        for row in spec['capacity']['demand'].values():
            row['output_tokens']=60
        for total,expected in ((240,'DRAFT'),(239,'NEEDS_REVISION')):
            spec['limits']['total_output_tokens']=total
            result=design.preview(spec)
            self.assertEqual(result['status'],expected)
            compute=result['recommendation']['compute']
            self.assertEqual((compute['output_ceiling'],compute['serialized_seconds']),(240,400))

    def test_filter_capacity_before_ranking_and_keep_history(self):
        spec=sample()
        p=spec['routing']['profiles']
        calibration=spec['capacity']['profiles']
        for name,v in [('fast',20000),('proven',5000),('unqualified',80000)]:
            p[name]=routing.describe(dict(kind='ollama',model=name),['adc','differences','detection'] if name!='unqualified' else [])
            calibration[name]=settings(fingerprint=p[name]['fingerprint'],output_milli_tps=v)
        spec['routing']['records']=[issued('proven',p['proven'],['adc'])]
        rec=design.preview(spec)['recommendation']
        self.assertEqual(rec['blockers'],[])
        self.assertEqual(rec['routing']['assignments']['a']['mode'],'EVIDENCED')
        self.assertEqual(rec['capacity']['tasks']['a']['alternatives'],['fast'])
        self.assertEqual(rec['capacity']['tasks']['c']['profile'],'fast')
        self.assertEqual(rec['capacity']['tasks']['b']['profile'],'local_coder')

    def test_no_fallback_to_fixture_or_profile_alias(self):
        for desc in (routing.describe(dict(kind='custom',model='fake',adapter='tests.pool_adapter:offline'),['adc']),
                     sized()['routing']['profiles']['local_coder']):
            spec=sized()
            spec['routing']['profiles']['alias']=desc
            with self.assertRaises(ValueError):
                design.preview(spec)

    def test_impossible_offer_cannot_lock(self):
        tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        exercise=shutil.copytree(ROOT/'docs/vibration-plan/exercise',tmp/'exercise')
        dest=tmp/'run'
        (exercise/'design.json').write_text(json.dumps(sample()))
        self.assertEqual(dialogue.begin(dest,exercise)['status'],'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            dialogue.respond(dest,'yes',fixture=True)
        self.assertFalse((dest/'run.db').exists())

    def test_new_cost_means_new_offer(self):
        tmp=Path(self.enterContext(tempfile.TemporaryDirectory()))
        exercise=shutil.copytree(ROOT/'docs/vibration-plan/exercise',tmp/'exercise')
        dest=tmp/'run'
        spec=sized()
        (exercise/'design.json').write_text(json.dumps(spec))
        offered=dialogue.begin(dest,exercise)
        spec['capacity']['reserve_ms']+=10
        (exercise/'design.json').write_text(json.dumps(spec))
        new=dialogue.respond(dest,'yes',fixture=True)
        self.assertNotEqual(offered['scope_id'],new['scope_id'])
        self.assertFalse((dest/'run.db').exists())

    def test_faster_provider_does_not_displace_feasible_allocation(self):
        spec=sized()
        for row in spec['capacity']['demand'].values():
            row['output_tokens']=60
        spec['capacity']['profiles']['local_coder'].update(max_output_tokens=60)
        desc=routing.describe(dict(kind='ollama',model='fast'),['adc','validation','differences','detection'])
        spec['routing']['profiles']['fast']=desc
        spec['capacity']['profiles']['fast']=settings(fingerprint=desc['fingerprint'],output_milli_tps=50000)
        for total,expected in [(240,0),(691,0),(692,1),(1144,2),(2048,4)]:
            spec['limits']['total_output_tokens']=total
            report=design.preview(spec)
            self.assertEqual(report['status'],'DRAFT')
            tasks=report['recommendation']['capacity']['tasks']
            self.assertEqual(sum(row['profile']=='fast' for row in tasks.values()),expected)
            for row in tasks.values():
                for other in row['alternatives']:
                    self.assertLessEqual(sum(r['output_limit'] for r in tasks.values())-row['output_limit']
                                         +row['comparisons'][other]['output_limit'],total)

    def test_profile_limit_rechecked_before_pickup(self):
        spec=sized()
        cfg=dict(kind='ollama',model='slow',timeout=5,max_tokens=15)
        spec['routing']['profiles']['local_coder']=routing.describe(cfg,['adc','validation','differences','detection'])
        spec['capacity']['profiles']['local_coder']['fingerprint']=digest(cfg)
        rec=design.preview(spec)['recommendation']
        with self.assertRaisesRegex(ValueError,'tighter'):
            worker.check_route({'plan':{'scope':{'recommendation':rec}}},'b','local_coder',cfg)

    def test_fitted_output_and_timeout_are_sent_and_logged(self):
        from aura.pool import run_wave
        from aura.progress import progress
        folder=Path(self.enterContext(tempfile.TemporaryDirectory()))
        project,cfg=setup(folder)
        spec=dialogue.read(project/'design.json')
        rule=spec['routing']
        policy=dict(max_parallel_calls=1,reserve_ms=0,profiles={},demand={})
        for key,desc in rule['profiles'].items():
            policy['profiles'][key]=settings(fingerprint=desc['fingerprint'],source='fixture',
                max_output_tokens=500,timeout_seconds=30,output_milli_tps=30000)
        for module in rule['needs']:
            policy['demand'][module]=dict(prompt_tokens=50,output_tokens=450)
        spec['capacity']=policy
        (project/'design.json').write_text(json.dumps(spec))
        root=folder/'run'
        offered=dialogue.begin(root,project)
        self.assertEqual(offered['staffing']['cap'],1)
        dialogue.respond(root,'yes',fixture=True)
        q=Queue(root/'run.db')
        self.assertEqual(run_wave(root,None,routing_file=cfg),{'a':'AWAITING_INSPECTION'})
        self.assertEqual(run_wave(root,None,routing_file=cfg),{})
        self.assertEqual(q.snapshot()['tasks']['b']['attempt'],0)
        receipt=dialogue.read(root/'receipts/a-1.json')
        self.assertEqual((receipt['timeout_seconds'],receipt['max_output']),(30,500))
        proposed=dialogue.read(root/'proposals/a-1.json')
        handle=q.submit('a',proposed,worker='provider-a')
        self.assertEqual(q.check('a','quality',handle)['status'],'PASS')
        self.assertEqual(progress(root)['supervision']['ready'],['b'])

    def test_infeasible_budget_does_not_suggest_an_unaffordable_backup(self):
        spec=sized()
        alias=routing.describe(dict(kind='ollama',model='alternate'),['adc','validation','differences','detection'])
        spec['routing']['profiles']['backup']=alias
        spec['capacity']['profiles']['backup']=settings(fingerprint=alias['fingerprint'])
        spec['limits']['total_output_tokens']=2047
        record=design.preview(spec)
        self.assertEqual(record['status'],'NEEDS_REVISION')
        self.assertTrue(all(not r['alternatives'] for r in record['recommendation']['capacity']['tasks'].values()))

    def test_cli_unavailable_profile_restores_without_duplicate_work(self):
        from aura import __main__ as cli
        from argparse import Namespace
        parent=Path(self.enterContext(tempfile.TemporaryDirectory()))
        root=parent/'run'
        exercise,cfg=setup(parent)
        dialogue.begin(root,exercise)
        dialogue.respond(root,'yes',fixture=True)
        original=cfg.read_text()
        cfg.write_text(original.replace('profiles.signals','profiles.absent'))
        args=Namespace(command='supervise',run=root,config=cfg,manager=None,task='a')
        with patch.object(cli,'output') as emit:
            self.assertEqual(cli.parallel(args),1)
            stats=emit.call_args.args[0]
            self.assertIn('a',stats['groups']['chief']['blockers'])
            for row in (stats['programme']['escalations'][0],stats['supervision']['escalations'][0],
                        stats['supervision']['recovery']['cases'][0]):
                self.assertEqual(row['owner'],'programme')
            cfg.write_text(original)
            self.assertEqual(cli.parallel(args),0)
            self.assertEqual(cli.parallel(args),0)
        self.assertEqual(sum(e['action']=='PICKUP' for e in Queue(root/'run.db').snapshot()['events']),1)
