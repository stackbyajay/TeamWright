"""Offline controls. No credentials and no request to an external service."""
import copy
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import time
from unittest import TestCase
from unittest.mock import Mock, patch

from aura import reference812 as ref
from aura import reference_run as runner
from aura.engineering import digest
from aura.ramp_trace import private_key, public_task


def reply(answer=None):
    if answer is None:
        answer=dict(private_key(),cause='Synthetic gate control only.')
    return {'status':'completed','model':ref.MODEL,'usage':{
        'total_input_tokens':1000,'total_output_tokens':400,'total_thought_tokens':1600,
        'total_tokens':3000,'total_tool_use_tokens':0,'total_cached_tokens':100},
        'steps':[{'type':'thought'}, {'type':'model_output','content':[
            {'type':'text','text':json.dumps(answer)}]}]}


def opinions(a):
    return [dict(reader=r, answer=digest(a), mechanism=True, accurate=True,no_fix=True,
                 why='Simulated approval for branch coverage.') for r in ('a','b')]


class PublicOnly(TestCase):
    def test_no_solutions_in_developer_payload(self):
        t=public_task()
        d=ref.request('repair')
        data=json.loads(d['input'].split('\n',1)[1])
        self.assertEqual(data,{k:t[k] for k in ('contract','starter','public')})
        self.assertNotIn('cause',d['input'])
        self.assertNotIn('probe',d['input'])
        self.assertNotIn('previous_interaction_id',d)

    def test_no_answers_in_diagnosis_payload(self):
        tx=ref.request('diagnose')['input']
        task=json.loads(tx.split('\n',1)[1])
        self.assertEqual(set(task),{'contract','numbered','public','probes'})
        self.assertEqual(set(task['probes']),{'A','B'})
        for values in task['probes'].values():
            self.assertEqual(set(values),{'start','targets','num','den'})

    def test_model_and_pricing(self):
        self.assertEqual(ref.MAX_STAGE,180224)
        self.assertLessEqual(2*ref.MAX_STAGE,ref.LIMIT)
        for stage in ref.STAGES:
            body=ref.request(stage)
            self.assertLessEqual(len(ref.wire(body)),4096)
            self.assertEqual(body['model'],'gemini-4-carbon')
            self.assertEqual(body['service_tier'],'standard')
            self.assertFalse(body['store'])
            self.assertNotIn('tools',body)
            self.assertEqual(body['generation_config']['max_output_tokens'],8192)

    def test_billing_includes_thinking_no_cache_discount_assumed(self):
        r=ref.receipt(reply(),'diagnose')
        self.assertEqual(r['list_price_microusd'],44000)

    def test_reject_misaccounted_usage(self):
        for patch_data in [
            {'total_thought_tokens':None}, {'total_thought_tokens':0},
            {'total_input_tokens':4097,'total_tokens':6097},
            {'total_output_tokens':8192,'total_tokens':10792},
            {'total_input_tokens':True}, {'total_cached_tokens':1200},
            {'total_tool_use_tokens':1},{'service_tier':'priority'},
            {'grounding_tool_count':[{'count':1}]},
        ]:
            item=reply()
            item['usage'].update(patch_data)
            with self.subTest(patch=patch_data),self.assertRaises(ValueError):
                ref.receipt(item,'diagnose')

    def test_no_fallback_or_tool_call(self):
        for change in [{'model':'other'},{'status':'incomplete'},{'steps':[{'type':'tool_call'}]},
                       {'service_tier':'priority'}]:
            with self.assertRaises(ValueError):
                ref.receipt({**reply(),**change},'diagnose')

    def test_wrong_location_and_counterfactual(self):
        good=dict(private_key(),cause='test')
        for key in ('line','first_wrong_tick','actual','expected'):
            bad=copy.deepcopy(good)
            if type(bad[key]) is int:
                bad[key]+=1
            else:
                bad[key]['A'][0]=False
            self.assertFalse(ref.grade_diagnosis(bad)['exact'])
            with self.assertRaises(ValueError):
                ref.review_decision(bad,opinions(bad))

    def test_semantic_readings_must_bind_the_exact_reply(self):
        a=dict(private_key(),cause='test')
        for patch_data in [{'reader':' A '},{'answer':digest({})},{'accurate':False},
                           {'mechanism':1},{'no_fix':False},{'why':''}]:
            pair=opinions(a)
            pair[1].update(patch_data)
            with self.assertRaises(ValueError):
                ref.review_decision(a,pair)


class Ledger(TestCase):
    def setUp(self):
        self.loc=Path(self.enterContext(TemporaryDirectory()))
        self.owner=dict(experiment=ref.EXPERIMENT, plan=ref.fingerprint(ref.plan()),
                        model=ref.MODEL,limit_microusd=400000,approved=True,host='Muse VPS',role='owner')
        self.ready=dict(plan=self.owner['plan'],access=True,quota=True,standard_price=True,
                        input_bound=True,no_other_launch=True,checked_utc=int(time()))
        self.fake=Mock(return_value=reply())
        self.enterContext(patch.object(runner,'_post',side_effect=AssertionError('network disabled')))

    def run_stage(self,name='diagnose',readings=None):
        return runner.issue(self.loc,name,self.owner,self.ready,readings,transport=self.fake)

    def test_owner_required(self):
        for k,v in [('approved',False),('model','other'),('limit_microusd',600000),
                    ('plan','stale'),('host','other')]:
            with self.assertRaises(ValueError):
                runner.issue(self.loc,'diagnose',dict(self.owner,**{k:v}),self.ready,transport=self.fake)
        self.fake.assert_not_called()

    def test_current_preflight_required(self):
        for k,v in [('input_bound',False),('quota',0),('access',False),('no_other_launch',False),
                    ('checked_utc',int(time())-3605),('standard_price',False)]:
            with self.assertRaises(ValueError):
                runner.issue(self.loc,'diagnose',self.owner,dict(self.ready,**{k:v}),transport=self.fake)
        self.fake.assert_not_called()

    def test_repair_before_review_denied(self):
        with self.assertRaises(ValueError):
            self.run_stage('repair')
        self.fake.assert_not_called()

    def test_prediction_failure_blocks_repair(self):
        a=dict(private_key(),cause='test',first_wrong_tick=2)
        self.fake.return_value=reply(a)
        self.assertEqual(self.run_stage()['status'],'DIAGNOSIS_FAILED')
        with self.assertRaises(ValueError):
            self.run_stage('repair',opinions(a))
        self.assertEqual(self.fake.call_count,1)

    def test_missing_reading_does_not_spend_repair(self):
        row=self.run_stage()
        with self.assertRaises(ValueError):
            self.run_stage('repair',opinions(row['receipt']['answer'])[:1])
        self.assertIsNone(runner.status(self.loc)['repair'])
        self.assertEqual(self.fake.call_count,1)

    def test_completed_slots_not_reusable(self):
        d=self.run_stage()
        votes=opinions(d['receipt']['answer'])
        self.fake.return_value=reply({'source':public_task()['starter']})
        self.assertEqual(self.run_stage('repair',votes)['status'],'SOURCE_REQUIRES_INSPECTION')
        for stage in ref.STAGES:
            with self.assertRaises(ValueError):
                self.run_stage(stage,votes if stage=='repair' else None)
        self.assertEqual(self.fake.call_count,2)

    def test_failure_is_terminal(self):
        self.fake.side_effect=TimeoutError('example')
        self.assertEqual(self.run_stage()['status'],'HOLD_SPENT')
        with self.assertRaises(ValueError):
            self.run_stage()
        self.assertEqual(self.fake.call_count,1)

    def test_interruption_after_reservation(self):
        self.fake.side_effect=KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            self.run_stage()
        self.assertEqual(runner.status(self.loc)['diagnose']['status'],'UNCERTAIN_SPENT')
        with self.assertRaises(ValueError):
            self.run_stage()
        self.assertEqual(self.fake.call_count,1)

    def test_corrupt_local_receipt(self):
        d=self.run_stage()
        with sqlite3.connect(self.loc/'calls.sqlite') as db:
            db.execute("UPDATE calls SET outcome=replace(outcome,'44000','44001')")
        db.close()
        with self.assertRaises(ValueError):
            self.run_stage('repair',opinions(d['receipt']['answer']))
        self.assertEqual(self.fake.call_count,1)

    def test_malformed_text_preserves_spend(self):
        bad=reply()
        bad['steps'][1]['content'][0]['text']='bad'
        self.fake.return_value=bad
        row=self.run_stage()
        self.assertEqual(row['status'],'HOLD_SPENT')
        self.assertEqual(row['billing']['list_price_microusd'],44000)
        self.assertEqual(row['reservation']['mode'],'FIXTURE')

    def test_lost_db_halts(self):
        self.run_stage()
        (self.loc/'calls.sqlite').unlink()
        with self.assertRaises(ValueError):
            self.run_stage()
        self.assertEqual(self.fake.call_count,1)

    def test_lost_row_halts(self):
        self.run_stage()
        with sqlite3.connect(self.loc/'calls.sqlite') as db:
            db.execute('DELETE FROM calls')
        db.close()
        with self.assertRaises(ValueError):
            self.run_stage()
        self.assertEqual(self.fake.call_count,1)

    def test_no_fixture_to_live_transition(self):
        r=self.run_stage()
        with patch.dict('os.environ',{'GEMINI_API_KEY':'test-placeholder'}), self.assertRaises(ValueError):
            runner.issue(self.loc,'repair',self.owner,self.ready,opinions(r['receipt']['answer']))
        runner._post.assert_not_called()
