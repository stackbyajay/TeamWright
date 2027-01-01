"""Regression checks for estimates, staffing, onboarding and approval boundaries."""
from argparse import Namespace
from copy import deepcopy
import json
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import calibration, capacity, design, dialogue, manager, providers, routing, team
from aura.engineering import digest
from aura.hierarchy import hierarchy
from aura.pool import run_wave
from aura.queue import Queue
from aura.resource import ResourceBusy, admission
from tests.test_providers import PACKET, OLLAMA, LOCAL_REPLY
from tools.check_team49 import setup

ROOT = Path(__file__).resolve().parents[1]


def simple(roster, skills=('x','y')):
    profiles = {k:routing.describe(dict(kind='custom', model=k, adapter='tools.check_team49:offline'), v)
                for k,v in roster.items()}
    names = ['part_'+str(i) for i in range(len(skills))]
    return dict(goal='Study workload', outcome='Cover all outputs', constraints=['Use local fixtures.'],
        inputs=['input'], questions={}, limits=dict(workers=3,tokens_per_call=512,
            total_output_tokens=512*len(skills),seconds_per_call=60),
        contracts=[dict(module=m,reads=['input'],produces='out_'+m,risk='standard',check='Check value.')
                   for m in names],
        routing=dict(needs=dict(zip(names,([s] for s in skills))),profiles=profiles,records=[]),
        management=dict(project_id='sizing',roster={k:'core' for k in profiles}))


class Team(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.project,self.config=setup(self.root)
        self.path=self.project/'design.json'
        self.spec=dialogue.read(self.path)
        self.policy=self.spec['management']
        self.policy['project_id']='test_'+secrets.token_hex(6)

    def start(self):
        self.path.write_text(json.dumps(self.spec))
        self.run=self.root/'run'
        self.offer=dialogue.begin(self.run,self.project)
        self.assertEqual(self.offer['status'],'AWAITING_CONFIRMATION')
        self.assertFalse((self.run/'run.db').exists())
        dialogue.respond(self.run,'yes',fixture=True)
        self.queue=Queue(self.run/'run.db')
        return self.queue.snapshot()

    def test_archived_forecast_is_a_warning_in_new_design(self):
        spec=dialogue.read(ROOT/'docs/capacity/vibration.json')
        self.assertEqual(design.preview(spec)['status'],'NEEDS_REVISION')
        spec['management']=dialogue.read(ROOT/'docs/team/vibration-roster.json')
        preview=design.preview(spec)
        self.assertEqual(preview['status'],'DRAFT')
        rec=preview['recommendation']
        self.assertEqual(rec['capacity']['tasks']['a']['signal'],'TIME_LIMIT')
        self.assertEqual(rec['compute']['seconds_per_call'],600)
        self.assertEqual([w.get('task') for w in rec['management']['warnings']],['a','c','d',None])
        self.assertFalse(preview['dispatched'])

    def test_work_drives_range_without_any_history(self):
        del self.spec['capacity']
        first=design.preview(self.spec)
        self.policy.update(novel=[],uncertainties={'freight_limit':'Unsettled tie handling.'})
        second=design.preview(self.spec)
        self.assertEqual(first['status'],'DRAFT')
        a,b=first['scope']['work_minutes'],second['scope']['work_minutes']
        self.assertGreater(a['c'][1],b['c'][1])
        self.assertLess(a['b'][1],b['b'][1])
        self.assertEqual(a['a'],b['a'])

    def test_slow_history_does_not_widen_task_range_or_change_lease(self):
        expected=design.preview(self.spec)['scope']['work_minutes']
        self.spec['capacity']['profiles']['operations']['output_milli_tps']=1
        state=self.start()
        self.assertEqual(self.offer['work']['a']['build_minutes'],expected['a'])
        claim=next(e for e in state['events'] if e['action']=='CLAIM' and e['task']=='a')
        self.assertEqual(claim['until']-claim['at'],3600)
        self.assertEqual(run_wave(self.run,None, routing_file=self.config,task_id='a'),
                         {'a':'AWAITING_INSPECTION'})
        self.assertEqual(dialogue.read(self.run/'receipts/a-1.json')['timeout_seconds'],60)

    def test_soft_target_and_explicit_deadline_are_separate(self):
        self.policy['target_minutes']=1
        self.assertEqual(design.preview(self.spec)['status'],'DRAFT')
        self.spec['deadline_minutes']=1
        self.assertEqual(design.preview(self.spec)['status'],'NEEDS_REVISION')

    def test_large_contract_warns_about_lease(self):
        s=simple(dict(ava=['x']),('x',))
        first=s['contracts'][0]
        s['contracts'] += [dict(first,produces='value_'+str(i)) for i in range(27)]
        d=design.preview(s)
        self.assertEqual(d['status'],'DRAFT')
        self.assertGreaterEqual(d['scope']['work_minutes']['a'][0],60)
        self.assertEqual(d['recommendation']['management']['warnings'][0]['signal'],'LEASE_RISK')

    def test_charge_actual_ceiling_even_if_output_demand_is_uncertain(self):
        self.spec['capacity']['demand']['freight_bookings']['output_tokens']=600
        result=design.preview(self.spec)
        self.assertEqual(result['status'],'DRAFT')
        self.assertEqual(result['recommendation']['capacity']['tasks']['a']['signal'],'OUTPUT_LIMIT')
        self.spec['limits']['total_output_tokens']-=1
        self.assertEqual(design.preview(self.spec)['status'],'NEEDS_REVISION')

    def test_unmeasured_assignment_respects_pinned_fractional_timeout(self):
        self.spec['capacity']['profiles'].pop('operations')
        profile=dict(kind='custom',adapter='tools.check_team49:offline',model='operations',
                     timeout=30.5,max_tokens=256)
        self.spec['routing']['profiles']['operations']=routing.describe(profile,['manifest'])
        self.config.write_text(self.config.read_text().replace('[profiles.operations]',
                       '[profiles.operations]\nmax_tokens=256\ntimeout=30.5'))
        self.start()
        outcomes=run_wave(self.run,None,routing_file=self.config,task_id='a')
        self.assertEqual(outcomes['a'],'AWAITING_INSPECTION')
        receipt=dialogue.read(self.run/'receipts/a-1.json')
        self.assertEqual((receipt['timeout_seconds'],receipt['max_output']),(30.5,256))
        rec=self.offer['recommendation']
        capacity.check_limits(rec,'a',receipt)
        for t in (0,True,60.1,-1):
            with self.assertRaises(ValueError):
                capacity.check_limits(rec,'a',dict(receipt,timeout_seconds=t))

    def test_assign_scarce_skills_before_considering_names(self):
        for key,other in [('anna','zara'),('zara','anna')]:
            s=simple({key:['x','y'],other:['x']})
            s['deadline_minutes']=35
            d=design.preview(s)
            self.assertEqual(d['status'],'DRAFT')
            self.assertEqual(d['recommendation']['management']['assigned'],{'a':other,'b':key})
            self.assertEqual(d['recommendation']['selected']['cap'],2)

    def test_history_cannot_force_an_unbriefed_hire(self):
        for name in ('operations','compliance'):
            self.spec['routing']['profiles'][name]['trial_skills']=['manifest','validation']
        self.policy.pop('brief')
        self.spec['capacity']['profiles']['operations']['output_milli_tps']=1
        d=design.preview(self.spec)
        self.assertEqual(d['status'],'DRAFT')
        self.assertEqual(d['recommendation']['management']['temporary_assignments'],[])

    def test_reuse_employee_but_never_double_book(self):
        s=simple(dict(anya=['x'],kiran=['y']),('x','x','y'))
        d=design.preview(s)
        self.assertEqual(d['delegation']['first_after_confirmation'],['a','c'])
        self.assertEqual(d['delegation']['waiting_for_capacity'],['b'])
        for case in ('low','high'):
            plan=d['forecast'][case]['schedule']
            self.assertGreaterEqual(plan['b']['start'],plan['a']['verified'])

    def test_project_brief_only_no_private_notes(self):
        note=dict(project_id=self.policy['project_id'],module='freight_limit',source='demo_replay',
                  outcome='FAILED',mode='FIXTURE',reason='private diagnosis',missed='private condition',
                  change='private correction',record='a'*64)
        self.policy['lessons']=[dict(note,snapshot=digest(note))]
        state=self.start()
        brief=manager.assignment(state,'b')['brief']
        self.assertIn(self.policy['brief'][0],brief)
        self.assertNotIn('private diagnosis',brief)
        self.assertNotIn('private correction',brief)
        self.assertNotIn('snapshot',brief)
        self.assertEqual(calibration.calibrate(self.run)['profiles'],{})

    def test_shallow_or_wrong_project_notes_rejected(self):
        note=dict(project_id='unrelated',module='freight_limit',source='operator',mode='FIXTURE',
                  outcome='EARLY',reason='reuse',missed='design',change='compare',record='f'*64)
        self.policy['lessons']=[dict(note,snapshot=digest(note))]
        with self.assertRaises(ValueError):
            design.preview(self.spec)
        self.policy['lessons'][0]['project_id']=self.policy['project_id']
        with self.assertRaises(ValueError):
            design.preview(self.spec)

    def test_resource_capacity_and_tampered_management_view(self):
        self.policy['resource']=dict(name='local',slots=2)
        d=design.preview(self.spec)
        for change in (dict(resource=dict(name='local',slots=1)),dict(active_members=[]),
                       dict(roster=dict(self.policy['roster'],operations='unavailable'))):
            view=deepcopy(d['forecast'])
            view['recommendation']['management'].update(change)
            with self.assertRaises(ValueError):
                hierarchy(view)
        self.policy['resource']['slots']=1
        self.assertEqual(design.preview(self.spec)['forecast']['staffing']['cap'],1)

    def test_quality_and_manager_names_cannot_be_used_for_builders(self):
        for labels in (['Quality'],['chief'],['programme'],['Engineer-a'],['ANA','ana']):
            with self.subTest(labels=labels), self.assertRaises(ValueError):
                design.preview(simple({k:['x','y'] for k in labels}))

    def test_case_change_cannot_gain_another_slot(self):
        base=dict(project_id=self.policy['project_id'],roster={'Asha':'core'})
        with admission(base,'Asha'):
            with self.assertRaises(ResourceBusy), admission(dict(base,roster={'asha':'core'}),'asha'):
                self.fail('overlapping pickup')

    def test_tampered_team_offer_needs_fresh_confirmation(self):
        self.path.write_text(json.dumps(self.spec))
        run=self.root/'run'
        dialogue.begin(run,self.project)
        self.policy['brief']=['A revised unloading convention needs review.']
        self.path.write_text(json.dumps(self.spec))
        try:
            result=dialogue.respond(run,'yes',fixture=True)
        except ValueError:
            pass
        self.assertFalse((run/'run.db').exists())

    def test_calibration_requires_matching_complete_telemetry(self):
        reply=dict(LOCAL_REPLY,load_duration=100000001,prompt_eval_count=200,prompt_eval_duration=1000000000,
                   eval_count=15,eval_duration=2000000000)
        usage={}
        with patch.object(providers,'_request',return_value=json.dumps(reply).encode()):
            providers.propose(PACKET,OLLAMA,usage=usage)
        rec=dict(usage,provider='ollama',status='AWAITING_INSPECTION')
        self.assertEqual(calibration.measure(rec),dict(startup_ms=101,prompt_milli_tps=200000,
                                                     output_milli_tps=7500))
        for change in (dict(provider='custom'),dict(status='TIMEOUT'),dict(generation_ns=True),
                       dict(output_tokens=0),dict(prompt_eval_ns=None)):
            self.assertIsNone(calibration.measure(dict(rec,**change)))
