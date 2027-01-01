"""A fresh context for each role, without network requests or real model output."""
from copy import deepcopy
from pathlib import Path
import unittest

from aura import paired_model as model
from aura.engineering import load_project


GUIDE = dict(action='guide',message='Retain the original assignment.',
             steps=[dict(do='Check the input constraints.',check=1),
                    dict(do='Check the output types.',check=1)])


class Requests(unittest.TestCase):
    def setUp(self):
        self.job = load_project(Path(__file__).parent/'fixtures/dma44')['jobs']['a']
        self.solo = model.request(self.job,'solo','engineer',[])
        self.lead = model.request(self.job,'guided','manager',[])
        self.entry = dict(name='manager',state='RECEIVED',request=self.lead[1],elapsed=10.,
                          response=dict(model=model.MODEL,done=True,prompt_eval_count=410,
                                        prompt_eval_cached_count=0,eval_count=100))

    def meter(self, entry):
        return model.meter('guided','manager',entry,self.lead,[])

    def test_strict_meter_and_cold_context(self):
        for field,invalid in [('prompt_eval_cached_count',1), ('prompt_eval_cached_count',False),
                              ('prompt_eval_count',False),('prompt_eval_count',9999),('truncated',True),
                              ('eval_count',161),('remote_host','unexpected'),('model','other')]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.meter(dict(self.entry,response=dict(self.entry['response'],**{field:invalid})))
        for field in ('prompt_eval_count','prompt_eval_cached_count','eval_count','model'):
            entry=deepcopy(self.entry)
            del entry['response'][field]
            with self.subTest(absent=field), self.assertRaises(ValueError):
                self.meter(entry)

    def test_type_change_is_protocol_drift(self):
        for field,value in [('temperature',False),('num_predict',160.0),('num_ctx',2048)]:
            entry=deepcopy(self.entry)
            entry['request']['options'][field]=value
            with self.subTest(field=field),self.assertRaises(ValueError):
                self.meter(entry)

    def test_same_public_packet_with_no_private_or_prior_messages(self):
        entry=self.meter(self.entry)
        guided=model.request(self.job,'guided','engineer',[entry],GUIDE)
        engineer=self.solo[1]['messages']
        self.assertEqual(guide_system:=guided[1]['messages'][0],engineer[0])
        self.assertEqual(guide_system['role'],'system')
        self.assertEqual(self.lead[1]['messages'][1],engineer[1])
        public=engineer[1]['content']
        before,rest=public.split('Starter ',1)
        content=guided[1]['messages'][1]['content']
        self.assertTrue(content.startswith(before.rstrip()) and content.endswith('Starter '+rest))
        for step in GUIDE['steps']:
            self.assertIn(step['do'],content)
            self.assertNotIn(step['do'],public)
        altered=dict(self.job,private={'hidden.py':'NEVER SEND THIS'})
        self.assertEqual(model.request(altered,'solo','engineer',[]),self.solo)
        self.assertEqual(model.request(altered,'guided','manager',[]),self.lead)
        for _,body in (self.solo,self.lead,guided):
            self.assertEqual(body['model'],model.MODEL)
            self.assertEqual(len(body['messages']),2)
            self.assertEqual(body['keep_alive'],0)
            self.assertEqual(body['options']['temperature'],0)
        self.assertLessEqual(model.bound(guided[1])+410+100+608,3072)

    def test_no_wrong_channel_or_advice_beyond_budget(self):
        for arm,role,rows,advice in [('solo','engineer',[],GUIDE),('guided','manager',[],GUIDE),
                                     ('guided','engineer',[],GUIDE),('guided','engineer',[self.meter(self.entry)],None),
                                     ('guided','engineer',[dict(self.meter(self.entry),input_tokens=1450)],GUIDE)]:
            with self.subTest(arm=arm,role=role),self.assertRaises(ValueError):
                model.request(self.job,arm,role,rows,advice)
