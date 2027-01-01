"""Offline tests for measured evidence and v2 causal explanations."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from aura import trace82 as t, wav_worker81 as a, predict81
from aura.engineering import digest
from tools import demo80, measure82 as m, wav80

GOOD = dict(wav80.GOLD, rule='i * channels + channel', prediction=[[2],[1,5]])
FIRST = dict(GOOD, cause='A', prediction=[[2],[0,2]])
LAST = dict(FIRST, prediction=[[1],[0,2]])
DEPS = {k:{n+'.py':demo80.REFERENCE[n]} for k,n in list(a.MODULES.items())[:2]}
SOURCES = {**DEPS['a'],**DEPS['b'],m.D:a.FAULTY}


class Rules(unittest.TestCase):
    def test_polynomial(self):
        for rule in ('(channel+channels*i)','i*channels+channel+(i-i)','channel+channels*i*1'):
            self.assertTrue(t.rule_matches(rule))
            self.assertEqual(t.decide(dict(GOOD,rule=rule)),'INDEPENDENT_REVIEW')

    def test_beyond_stereo(self):
        for suffix in [' + channels-2',' + channel*(channel-1)',' + i*(i-1)*(i-2)']:
            self.assertFalse(t.rule_matches(GOOD['rule']+suffix))

    def test_expressions_are_data(self):
        for rule in (None,False,1,[],{},'i**channels','i*2+channel','i*channels+channel # OK',
                     'i*channels+channel+33-33','channel+i*channels+0x0','1/0','print(i)','i '*49,
                     '+i*channels+channel','i*channels\t+channel','i*channels+channel'+'+0'*15):
            self.assertFalse(t.rule_matches(rule),rule)

    def test_do_not_supply_missing_rule(self):
        with self.assertRaises(ValueError):
            t.assess(t.original(GOOD))

    def test_separate_sidecar(self):
        self.assertEqual(a.files('c',GOOD,measured=True),a.files('c',t.original(GOOD)))
        with self.assertRaises(ValueError):
            a.files('c',GOOD)

    def test_old_failure(self):
        self.assertEqual(t.decide(FIRST,LAST),'ESCALATE_REGRESSION')
        self.assertIn('local_prediction',t.assess(LAST)['mismatches'])

    def test_corrected(self):
        self.assertEqual(t.decide(FIRST,GOOD),'INDEPENDENT_REVIEW')
        self.assertFalse(t.assess(GOOD)['repair_authorized'])
        self.assertEqual(t.decide(dict(GOOD,rule='i'),GOOD),'INDEPENDENT_REVIEW')

    def test_regression_even_if_prediction_improves(self):
        self.assertEqual(t.decide(FIRST,dict(GOOD,rule='i')),'ESCALATE_REGRESSION')

    def test_equation_with_wrong_explanation(self):
        self.assertEqual(t.decide(dict(GOOD,cause='B')),'PUBLIC_CORRECTION')

    def test_exact_types(self):
        for key in ['expected','local','block','probe']:
            with self.assertRaises(ValueError):
                t.assess(dict(GOOD,**{key:True}))

    def test_unchanged_or_extra(self):
        self.assertEqual(t.decide(FIRST,dict(FIRST)),'ESCALATE_NO_PROGRESS')
        with self.assertRaises(ValueError):
            t.decide(GOOD,GOOD)


class Measure(unittest.TestCase):
    def setUp(self):
        self.row=m.measure(SOURCES,predict81.SAMPLES,2)

    def test_observations(self):
        t.validate(self.row,DEPS,a.FAULTY)
        self.assertEqual(self.row['observed'],[[2],[1,5]])
        self.assertEqual(self.row['events'][2],dict(channel=1,frame=2,required=2,actual=5))

    def test_width_above_stereo(self):
        data=[0,32767,-32768,0,0,32767]
        trace=m.measure(SOURCES,data,3)
        self.assertEqual(trace['observed'],[[],[1],[2,5]])
        self.assertEqual(trace['frames'],[[],[0],[0,1]])

    def test_no_rails(self):
        self.assertEqual(m.measure(SOURCES,[0,0,1,2,-32767,32766],3)['events'],[])

    def test_wrong_original(self):
        with self.assertRaises(ValueError):
            m.measure(dict(SOURCES,**{m.D:a.FAULTY+' '}),predict81.SAMPLES,2)

    def test_no_assumed_helpers(self):
        with self.assertRaises(ValueError):
            m.measure(dict(SOURCES,**{m.B:'def rail_frames(samples): return []'}),predict81.SAMPLES,2)

    def test_exact_trace(self):
        for key in self.row:
            changed=copy.deepcopy(self.row)
            changed[key]=False
            with self.assertRaises(ValueError):
                t.validate(changed,DEPS,a.FAULTY)

    def test_delivery(self):
        for old in (None,dict(answer=FIRST,public=t.assess(FIRST))):
            call=json.loads(a.request('c',{'diagnosis.py':''},DEPS,old,trace=self.row))
            msg=call['messages'][1]['content']
            self.assertEqual(msg.count('| ? |'),2)
            self.assertNotIn('[1,5]',msg.replace(' ',''))
            self.assertIn('rule',call['format']['required'])
            self.assertIn(a.FAULTY,msg)

    def test_trace_binding(self):
        with tempfile.TemporaryDirectory() as directory:
            home=Path(directory)
            body=json.dumps(self.row).encode()
            (home/'checks').mkdir()
            (home/'trace.json').write_bytes(body)
            receipt={}
            proof=dict(role='trace',status='PASS',trace_sha256=hashlib.sha256(body).hexdigest())
            (home/'checks/trace.json').write_text(json.dumps(proof))
            t.load(home,DEPS,a.FAULTY,receipt,create=True)
            self.assertEqual(receipt['trace_id'],digest(self.row))
            with self.assertRaises(ValueError):
                t.load(home,DEPS,a.FAULTY,dict(receipt,trace_id=''))
            (home/'trace.json').write_bytes(body+b' ')
            with self.assertRaises(ValueError):
                t.load(home,DEPS,a.FAULTY,receipt)

    def test_version_and_consent(self):
        jobs=[dict(id=k,module=v,needs=needs) for (k,v),needs in
              zip(a.MODULES.items(),[[],[],['a','b'],['a','b','c']])]
        spec=dict(wav_prediction='v2',constraints=[t.CONSENT],management=dict(verified_source=True),
                  delegation={},routing=dict(profiles=dict(profile=dict(kind='ollama',fingerprint=digest(a.PROFILE)))),
                  limits=dict(workers=1,tokens_per_call=512,total_output_tokens=4096,seconds_per_call=300))
        a.validate_design(spec,jobs)
        with self.assertRaises(ValueError):
            a.validate_design(dict(spec,constraints=[]),jobs)
