"""Hybrid investigation, gate, receipt and model-boundary checks. No provider access."""
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from aura import investigate83 as tool, predict81, wav_worker81 as worker
from aura.engineering import digest
from tools import demo80, measure82, wav80

S=predict81.SAMPLES
DEPS={k:{n+'.py':demo80.REFERENCE[n]} for k,n in list(wav80.NAMES.items())[:2]}
SOURCE={**DEPS['a'],**DEPS['b'],'scan_rails.py':worker.FAULTY}
PAIR=['fixed_stride_two','sample_offset']


def sample(n=2):
    return measure82.measure(SOURCE,S,n)


class Choice(unittest.TestCase):
    def test_stereo_tie(self):
        self.assertEqual(tool.survivors([sample()]),PAIR)
        self.assertIsNone(tool.decide([sample()])['mechanism'])

    def test_uninformative_first_option(self):
        self.assertEqual(tool.rank(S,PAIR),[dict(width=6,worst=2),dict(width=3,worst=1)])
        self.assertEqual(tool.next_width(sample()),3)

    def test_width_switch(self):
        self.assertEqual(tool.decide([sample(),sample(3)])['mechanism'],'sample_offset')
        self.assertEqual(tool.predictions(S,3)['fixed_stride_two'],[[],[1],[2,4]])
        self.assertEqual(sample(3)['observed'],[[],[1],[2,5]])

    def test_alternate_mechanism(self):
        t=sample(3)
        t['observed']=[[],[1],[2,4]]
        self.assertEqual(tool.decide([sample(),t])['mechanism'],'fixed_stride_two')

    def test_no_signal(self):
        self.assertIsNone(tool.select([0]*6,PAIR))
        self.assertEqual(tool.decide([sample(1)])['status'],'NO_FAILURE')
        self.assertIsNone(tool.decide([sample(1)])['mechanism'])

    def test_no_improvement(self):
        self.assertIsNone(tool.select(S,PAIR,[2,6]))
        self.assertIsNone(tool.select(S,PAIR,[]))
        self.assertIsNone(tool.select(S,['sample_offset']))

    def test_input_order(self):
        self.assertEqual(tool.select(S,PAIR[::-1],[3,6]),3)

    def test_unlisted(self):
        self.assertEqual(tool.decide([dict(sample(),observed=[[17],[16,18]])])['status'],'UNKNOWN')

    def test_malformed(self):
        for rows in ([[True],[1,5]],[[2.0],[1,5]],[[2],[1,-5]],[[2]],[]):
            with self.assertRaises(ValueError):
                tool.decide([dict(sample(),observed=rows)])

    def test_refuse_duplicate(self):
        for names,widths in [(PAIR,[3,3]),(PAIR*2,[3]),(['other','unknown'],[3])]:
            with self.assertRaises(ValueError):
                tool.rank(S,names,widths)

    def test_ambiguous_incomplete(self):
        for cases in ([],[sample()],[sample(3),sample()],[sample(),sample(6)]):
            with self.assertRaises(ValueError):
                tool.build(cases)

    def test_contradiction(self):
        t=sample(3)
        t['observed']=[[],[1],[2,4]]
        t['events'][-1]['actual']=4
        with self.assertRaises(ValueError):
            tool.build([sample(),t])

    def test_derived_answer(self):
        obj=tool.build([sample(),sample(3)])['answer']
        self.assertEqual(obj,dict(wav80.GOLD,prediction=[[2],[1,5]],rule='i * channels + channel'))

    def test_reject_inconsistent_events(self):
        for k in ['actual','required','frame','channel']:
            t=sample(3)
            t['events'][-1][k]+=1
            with self.assertRaises(ValueError):
                tool.build([sample(),t])


class Handoff(unittest.TestCase):
    def setUp(self):
        self.tmp=TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home=Path(self.tmp.name)
        (self.home/'checks').mkdir()
        self.data=tool.build([sample(),sample(3)])
        self.obj=self.data['answer']
        self.refs=dict(DEPS,c=worker.files('c',self.obj,measured=True))
        self.proof=dict(status='PASS',role='investigation',width=5,unique=True,
                        heldout_sha256='1'*64,investigation_sha256=self.save('investigation',self.data))
        self.save('checks/trace',dict(status='PASS',role='trace',trace_sha256=self.save('trace',sample())))
        self.save('checks/investigation',self.proof)
        self.receipt={}
        tool.load(self.home,DEPS,worker.FAULTY,self.receipt,create=True)

    def save(self,name,value):
        raw=json.dumps(value).encode()
        (self.home/(name+'.json')).write_bytes(raw)
        return sha256(raw).hexdigest()

    def test_no_model_on_tool_leg(self):
        self.assertTrue(tool.tool_task(dict(wav_prediction='v3',tool_tasks=['c']),'c'))
        self.assertFalse(tool.tool_task(dict(wav_prediction='v2',tool_tasks=['c']),'c'))
        self.assertFalse(tool.tool_task(dict(wav_prediction='v3',tool_tasks=['c']),'d'))

    def test_fake_meter(self):
        receipt=dict(provider='tool',requested_model=None,max_output=0,input_tokens=0,output_tokens=0,
                     prediction_mode='deterministic',tool=tool.TOOL,turns=[],prediction_records=[])
        tool.check_tool_receipt(receipt)
        for key,bad in [('turns',[{}]),('max_output',False),('prediction_mode','ollama'),
                        ('reported_model','x'),('output_tokens',1),('provider','custom')]:
            with self.assertRaises(ValueError):
                tool.check_tool_receipt(dict(receipt,**{key:bad}))

    def test_proof_changed(self):
        for key,bad in [('status','REJECT'),('width',3),('unique',1),('heldout_sha256','2'*64)]:
            self.save('checks/investigation',dict(self.proof,**{key:bad}))
            with self.assertRaises(ValueError):
                tool.load(self.home,DEPS,worker.FAULTY,self.receipt)

    def test_changed_receipt(self):
        for k in self.receipt:
            with self.assertRaises(ValueError):
                tool.load(self.home,DEPS,worker.FAULTY,dict(self.receipt,**{k:'0'*64}))

    def test_recomputed_record(self):
        bad=deepcopy(self.data)
        bad['answer']['cause']='A'
        self.save('checks/investigation',dict(self.proof,investigation_sha256=self.save('investigation',bad)))
        with self.assertRaises(ValueError):
            tool.load(self.home,DEPS,worker.FAULTY,{},create=True)

    def test_model_only_gets_public_explanation(self):
        body=worker.request('d',{'scan_rails.py':worker.FAULTY},self.refs,diagnosis=self.obj)
        prompt=json.loads(body)['messages'][1]['content']
        self.assertIn(tool.explains(self.obj),prompt)
        for mod in self.refs.values():
            self.assertIn(next(iter(mod.values())),prompt)
        for secret in ('heldout_sha256','investigation_id','heldout','test_integrated'):
            self.assertNotIn(secret,prompt)

    def test_inconsistent_handoff(self):
        with self.assertRaises(ValueError):
            worker.request('d',{'scan_rails.py':worker.FAULTY},self.refs,diagnosis=dict(self.obj,block=1))

    def test_unapproved_version(self):
        jobs=[dict(id=k,module=v,needs=deps) for (k,v),deps in
              zip(wav80.NAMES.items(),[[],[],['a','b'],['a','b','c']])]
        spec=dict(wav_prediction='v3',constraints=[tool.CONSENT],management=dict(verified_source=True),
                  delegation={},routing=dict(profiles=dict(profile=dict(kind='ollama',fingerprint=digest(worker.PROFILE)))),
                  limits=dict(workers=1,tokens_per_call=512,total_output_tokens=3072,seconds_per_call=300))
        worker.validate_design(spec,jobs)
        for edit in (dict(constraints=[]),dict(limits=dict(spec['limits'],total_output_tokens=4096))):
            with self.assertRaises(ValueError):
                worker.validate_design(dict(spec,**edit),jobs)
