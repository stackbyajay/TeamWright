"""Routing, accounting, and the independent review counterexamples."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import targeted, paired_model, feedback
from aura.engineering import digest
from tools import feedback45 as flow
from tests.test_comparison44 import write_fixture
from tests.test_feedback45 import answer

SPECIAL='qwen2.5-coder:14b-instruct-q3_K_S'
PIN='d'*64
RULE=dict(config='profiles.toml',profile='senior',manifest=PIN,
          skills={'arithmetic':['test_inc.Example.test_n']},minimum=1)


def reply(profile,body,role,deadline):
    result=answer(body,role)
    result['response']['model']=body['model']
    if role=='repair':
        result['response']['message']['content']=json.dumps(dict(cause='Missing addition',
                      edits=[dict(start=2,end=2,text='    return n+1')]))
    return result


class Policy(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        self.folder=self.base/'task'
        write_fixture(self.folder)
        self.rule=self.base/'rule.json'
        self.rule.write_text(json.dumps(RULE))
        self.config=self.base/'profiles.toml'
        self.config.write_text(f'[profiles.senior]\nkind="ollama"\nmodel="{SPECIAL}"\n')
        self.p=targeted.Study(self.folder,route=self.rule)
        self.r=self.base/'run'
        self.provider=patch.object(flow,'timed_call',side_effect=reply).start()
        self.service=patch.object(flow,'runtime').start()
        self.addCleanup(patch.stopall)

    def lock(self):
        flow.lock(self.p,self.r,digest(flow.preview(self.p)),'yes')

    def review(self,stage):
        item=flow.inspect(self.p,self.r)
        flow.review(self.p,self.r,stage,item['subject'],True,'Reviewed toy example only.')

    def submit(self,stage):
        flow.generate(self.p,self.r,stage)
        self.review(stage)
        flow.public(self.p,self.r,stage,trusted=True)

    def test_delegation_selects_only_the_approved_repair_model(self):
        self.lock()
        self.submit('draft')
        state=flow.status(self.p,self.r)
        self.assertEqual(state['route']['matched'],['arithmetic'])
        self.assertEqual(state['model'],SPECIAL)
        self.submit('repair')
        self.service.assert_called_with(name=SPECIAL,manifest=PIN)
        self.assertEqual([c.args[0]['model'] for c in self.provider.call_args_list],
                         [paired_model.MODEL,SPECIAL])
        flow.close(self.p,self.r)
        self.assertEqual(flow.grade(self.p,self.r,trusted=True)['result'],'PASS')

    def test_policy_change_stops_before_service(self):
        self.lock()
        self.submit('draft')
        self.rule.write_text(json.dumps(dict(RULE,minimum=2)))
        with self.assertRaises(ValueError):
            flow.generate(self.p,self.r,'repair')
        self.assertEqual(self.service.call_count,1)
        self.assertEqual(self.provider.call_count,1)

    def test_offline_specialist_cannot_fall_back(self):
        self.lock()
        self.submit('draft')
        self.service.side_effect=ValueError('offline')
        with self.assertRaises(ValueError):
            flow.generate(self.p,self.r,'repair')
        self.assertEqual(self.provider.call_count,1)
        self.assertFalse((self.r/'repair.reserved').exists())

    def test_wrong_specialist_receipt(self):
        self.lock()
        self.submit('draft')
        self.provider.side_effect=lambda p,b,r,d:answer(b,r)
        flow.generate(self.p,self.r,'repair')
        flow.close(self.p,self.r)
        self.assertEqual(flow.grade(self.p,self.r,trusted=True)['terminal_state'],'UNVERIFIED_METER')

    def test_status_unknown_does_not_poison_lock(self):
        with self.assertRaises(ValueError):
            flow.status(self.p,self.r)
        self.assertFalse(self.r.exists())
        self.lock()

    def test_absent_closure_is_not_retryable(self):
        self.lock()
        self.submit('draft')
        self.submit('repair')
        flow.close(self.p,self.r)
        flow.grade(self.p,self.r,trusted=True)
        (self.r/'closed.json').unlink()
        with self.assertRaises(ValueError):
            flow.status(self.p,self.r)

    def test_imported_draft_must_repeat_same_observations(self):
        self.p=self.folder
        self.lock()
        self.submit('draft')
        self.provider.side_effect=lambda p,b,r,d:dict(name=r,request=b,state='TIMEOUT',elapsed=320)
        flow.generate(self.p,self.r,'repair')
        flow.close(self.p,self.r)
        self.p=targeted.Study(self.folder,baseline=self.r)
        self.r=self.base/'another'
        self.lock()
        self.review('draft')
        original=flow._measure
        def drift(*args):
            result=original(*args)
            result['observations'][0]['detail']='different symptom'
            return result
        with patch.object(flow,'_measure',side_effect=drift),self.assertRaises(ValueError):
            flow.public(self.p,self.r,'draft',trusted=True)
        self.assertFalse((self.r/'draft-public.json').exists())
        self.assertEqual(self.provider.call_count,2)

    def test_time_carry_boundary(self):
        for elapsed,remaining in [(280,320),(188.8505,411),(3.5,596),(0.02,599)]:
            cost=dict(role='draft',max_output=352,timeout_seconds=280,input_tokens=344,
                      output_tokens=263,elapsed_seconds=elapsed)
            self.assertEqual(targeted.allocation([cost])[feedback.ARM]['repair'],(416,remaining))
            for invalid in [True,0,417,-2,2.0]:
                with self.assertRaises(ValueError):
                    targeted.allocation([cost],invalid)

    def test_subtest_repeats_do_not_escalate(self):
        rule=dict(RULE,skills=dict(timing=['T.x','T.y']),model=SPECIAL,minimum=2)
        for other,expected in [('T.x (n=2)',paired_model.MODEL),('T.y',SPECIAL)]:
            result=targeted.route(rule,dict(failed_ids=['T.x (n=1)'],error_ids=[other]))
            self.assertEqual(result['model'],expected)

    def test_invalid_route(self):
        job=flow.assignment(self.p)[1]
        for changes in [dict(minimum=True),dict(minimum=0),dict(minimum=3),
                        dict(skills={'a':['test_other.X.test_hidden']}),dict(manifest='x'),
                        dict(manifest=paired_model.MANIFEST),dict(typo=True)]:
            self.rule.write_text(json.dumps(dict(RULE,**changes)))
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                targeted.policy(self.rule,job)
        self.rule.write_text(json.dumps(RULE))
        for option in ['endpoint="https://example.org/api/chat"','key_env="UNUSED_ENV"','max_tokens=999']:
            self.config.write_text(f'[profiles.senior]\nkind="ollama"\nmodel="{SPECIAL}"\n'+option)
            with self.assertRaises(ValueError):
                targeted.policy(self.rule,job)
        self.config.write_text('[profiles.senior]\nkind="ollama"\nmodel="qwen2.5-coder:0.5b"')
        with self.assertRaises(ValueError):
            targeted.policy(self.rule,job)

    def test_receipt_self_consistent_wrong_body(self):
        job=flow.assignment(self.p)[1]
        for key in ('model','num_predict'):
            pair=feedback.request(job,'draft',[])
            if key=='model':
                pair[1]['model']=SPECIAL
            else:
                pair[1]['options']['num_predict']=353
            with self.assertRaises(ValueError):
                paired_model.meter(feedback.ARM,'draft',answer(pair[1],'draft'),pair,[],limits=feedback.LIMITS)
