import unittest,json
from tempfile import TemporaryDirectory
from pathlib import Path
from tools import demo84,trial84
from aura import budget84 as b,label84 as h
from aura.engineering import digest
from aura.queue import Queue,ready

class Investigation(unittest.TestCase):
    def test_infer(self):
        for item in h.MACHINES:
            r=h.investigate(lambda k:h.predict(item,*h.PROBES[k]))
            self.assertEqual(r['answer'],h.explain(item))
            self.assertEqual(r['status'],'UNIQUE')
    def test_unknown(self):
        for x in [None,[True],(7,),[7.0],[999],[-1],[False,7]]:
            self.assertEqual(h.investigate(lambda k:x)['status'],'UNKNOWN')
    def test_order(self):
        self.assertEqual(h.choose(h.MACHINES,list(reversed(h.PROBES))),'edge')
    def test_abstain(self):
        self.assertIsNone(h.choose(h.MACHINES[:3],['gray']))
        self.assertIsNone(h.choose(h.MACHINES,[]))
    def test_readings(self):
        r=h.measure()
        self.assertEqual(r['matches'],[['inclusive','lsb','continuous']])
        self.assertEqual(h.facts(r)[0],h.public_panel()[-1])
        self.assertEqual(r['answer']['data'],[3])
    def test_untrusted_claims(self):
        for item in h.MACHINES:
            x=h.explain(item)
            if item!=('inclusive','lsb','continuous'):
                with self.assertRaises(ValueError):h.artifact('diagnosis',x)
        with self.assertRaises(ValueError):h.artifact('diagnosis',dict(x,byte=True))
    def test_prompt_parity(self):
        panel=h.public_panel()
        for role in ('diagnosis','a','b','d','whole'):
            deps={} if role=='diagnosis' else {'diagnosis':h.measure()['answer']}
            if role=='d':deps.update({k:demo84.reply('hybrid',k,2) for k in 'ab'})
            msg=json.loads(h.request(role,panel,deps))['messages'][1]['content']
            self.assertIn(h.compact(panel),msg)
            for code in h.START.values():self.assertIn(code,msg)
            self.assertNotIn('reserved',msg)
    def test_lost_helper(self):
        with self.assertRaises(ValueError):h.request('d',[],{'diagnosis':{},'b':{}})
    def test_shape(self):
        with self.assertRaises(ValueError):h.artifact('whole',demo84.reply('hybrid','a',2))
    def test_no_alternate_scope(self):
        with self.assertRaises(ValueError):trial84.plain('a',{'ink_bits.py':'import time'})
    def test_queue_order(self):
        for arm in b.ARMS:
            with TemporaryDirectory() as d:
                q=Queue(Path(d)/'run.db')
                q.create(h.mission(arm),cap=1,attempt_limit=1)
                self.assertEqual(ready(q.snapshot()),['diagnosis'])
                with self.assertRaises(ValueError):q.claim('whole' if arm=='solo' else 'a','builder')
    def test_public_revisions(self):
        for arm in b.ARMS:
            role='whole' if arm=='solo' else 'a'
            self.assertTrue(trial84.public_test(role,demo84.reply(arm,role,1),h.public_panel()))
            self.assertFalse(trial84.public_test(role,demo84.reply(arm,role,2),h.public_panel()))

class Limits(unittest.TestCase):
    def setUp(self):
        self.body=h.request('diagnosis',h.public_panel(),{})
        self.row=dict(role='diagnosis',turn=1,decision='PUBLIC_REJECT',status='OK',seconds=4,timeout=300,prompt=300,generated=56)
    def test_time(self):
        self.assertEqual(b.reserve('solo','diagnosis',1,[],1195,self.body,True),5)
        for e in [-1,1200,True,float('nan')]:
            with self.assertRaises(ValueError): b.reserve('solo','diagnosis',1,[],e,self.body,True)
    def test_correction(self):
        self.assertEqual(b.reserve('solo','diagnosis',2,[self.row],5,self.body,True),300)
        for decision in ('ACCEPT','INDEPENDENT_REJECT','INCOMPLETE'):
            with self.assertRaises(ValueError):b.reserve('solo','diagnosis',2,[dict(self.row,decision=decision)],10,self.body,True)
    def test_past_charges(self):
        sums=b.rollup([self.row,dict(self.row,turn=2,generated=10)],True)
        self.assertEqual(sums['all']['generated'],66)
        self.assertEqual(sums['diagnosis']['last_turn']['generated'],10)
    def test_no_claim_of_zero(self):
        row=dict(self.row,status='INCOMPLETE',prompt=None,generated=None)
        self.assertEqual(b.usage([row],True),dict(requests=1,calls=1,prompt=None,generated=None))
    def test_context(self):
        x=json.loads(self.body)
        x['messages'][0]['content']='x'*4000
        with self.assertRaises(ValueError): b.reserve('solo','diagnosis',1,[],1,json.dumps(x).encode(),True)
    def test_provider(self):
        for change in [dict(model='other'),dict(stream=1),dict(format=h.schema('a'))]:
            body=json.dumps(dict(json.loads(self.body),**change)).encode()
            with self.assertRaises(ValueError): b.reserve('solo','diagnosis',1,[],1,body,True)
    def test_total(self):
        for n in (-2,0,True,513):
            with self.assertRaises(ValueError): b.usage([dict(self.row,generated=n)],True)
        with self.assertRaises(ValueError):b.usage([self.row]*5,True)
    def test_setting(self):
        body=json.loads(self.body)
        body['options']['temperature']=False
        with self.assertRaises(ValueError): b.reserve('solo','diagnosis',1,[],1,json.dumps(body).encode(),True)
    def test_missing_predecessor(self):
        with self.assertRaises(ValueError):b.reserve('hybrid','b',1,[],1,self.body,True)
    def test_transport_time(self):
        with self.assertRaises(ValueError):b.reserve('solo','diagnosis',2,[self.row],2,self.body,True)
