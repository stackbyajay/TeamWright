"""Public traces, receipt binding, and the consent boundary. No model calls."""
import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import providers, predict81 as p, wav_worker81 as w
from aura.engineering import digest
from tools import wav80, demo80

OK=dict(wav80.GOLD,prediction=[[2],[1,5]])
SWAP=dict(OK,block=1,cause='B',expected=0,prediction=[[0,2],[1]])


class Prediction(unittest.TestCase):
    def test_field_projection(self):
        obj=copy.deepcopy(OK)
        self.assertEqual(w.files('c',obj),{'diagnosis.py':'DIAGNOSIS = {"block":0,"cause":"C","expected":1,"local":2,"probe":1}\n'})
        self.assertEqual(OK,obj)
        self.assertFalse(p.assess(OK)['repair_authorized'])

    def test_counterexample(self):
        grade=p.assess(SWAP)
        self.assertEqual(grade['status'],'REJECT')
        self.assertIn('predicts 0',grade['feedback'])
        self.assertIn('reports 2',grade['feedback'])
        self.assertNotIn('[1,5]',grade['feedback'].replace(' ',''))
        self.assertEqual(p.decide(SWAP,OK),'INDEPENDENT_REVIEW')

    def test_skip_conventions(self):
        feedback=p.assess(dict(SWAP,cause='A'))['feedback']
        self.assertIn('original numbering',feedback)
        self.assertIn('renumbering',feedback)

    def test_copied_prediction_wrong_cause(self):
        wrong=p.assess(dict(OK,cause='B'))
        self.assertEqual(wrong['status'],'REJECT')
        self.assertIn('cause_prediction',wrong['mismatches'])

    def test_bad_probe(self):
        self.assertEqual(p.assess(dict(OK,probe=3))['mismatches'],['probe'])

    def test_hidden_channel(self):
        self.assertEqual(p.assess(dict(OK,prediction=[[2],[0,2]]))['status'],'REJECT')

    def test_first_mismatch(self):
        for key in ('local','block','expected'):
            self.assertIn(key,p.assess(dict(OK,**{key:9}))['mismatches'])

    def test_repeat_is_terminal(self):
        self.assertEqual(p.decide(SWAP,dict(reversed(list(SWAP.items())))),'ESCALATE_NO_PROGRESS')

    def test_passing_answer_cannot_be_retried(self):
        with self.assertRaises(ValueError):
            p.decide(OK,SWAP)

    def test_lost_event_is_regression(self):
        for before,after in [([[2],[0,2]],[[0],[0,2]]),([[0],[1,2]],[[0],[0,2]])]:
            self.assertEqual(p.decide(dict(OK,prediction=before),dict(OK,prediction=after)),'ESCALATE_REGRESSION')

    def test_malformed_rows(self):
        for rows in ([[True],[1,5]],[[2.0],[1,5]],[[2],[1,None]],[[2],[1,5,3,1]],[[2]],[[2],[-1]],'[[2],[1,5]]'):
            with self.assertRaises(ValueError):
                p.assess(dict(OK,prediction=rows))

    def test_duplicate_fields(self):
        with self.assertRaises(ValueError):
            providers._decode('{"block":0,"block":1}')

    def test_bad_scope(self):
        with self.assertRaises(ValueError):
            p.assess(dict(OK,approved=True))

    def test_no_second_request_on_invalid_source(self):
        for src in ['def channel_samples(:','def channel_samples(samples,channels,channel):\n    return 1//0']:
            with self.assertRaises(ValueError):
                w.grade('a',{'channel_samples.py':src},{})

    def test_bad_transport_responses(self):
        good=dict(model=w.PROFILE['model'],done=True,done_reason='stop',eval_count=10,prompt_eval_count=200,
                  message=dict(role='assistant',content=json.dumps(OK)))
        self.assertEqual(w.decode(json.dumps(good))[0],OK)
        for case in [dict(model='wrong'),dict(done=False),dict(done_reason='length'),dict(eval_count=True),
                     dict(eval_count=513),dict(remote_host='elsewhere'),dict(prompt_eval_count=0)]:
            with self.assertRaises(ValueError):
                w.decode(json.dumps(dict(good,**case)))

    def test_packet_projection(self):
        deps={k:{n+'.py':demo80.REFERENCE[n]} for k,n in list(w.MODULES.items())[:2]}
        for prior in (None,dict(answer=SWAP,public=p.assess(SWAP))):
            body=json.loads(w.request('c',{'diagnosis.py':wav80.BASE['diagnosis']},deps,prior))
            payload=body['messages'][1]['content']
            self.assertIn(wav80.BASE['scan_rails'],payload)
            for fn in deps.values():
                self.assertIn(next(iter(fn.values())),payload)
            self.assertNotIn('[1,5]',payload.replace(' ',''))
            self.assertNotIn(wav80.case()['diagnosis'],payload)
            self.assertEqual(body['options']['num_predict'],512)
        with self.assertRaises(ValueError):
            w.request('c',{'diagnosis.py':'x'},deps,dict(answer=OK,public=p.assess(OK)))

    def test_bad_dependency(self):
        with self.assertRaises(ValueError):
            w.request('d',{'scan_rails.py':'x'},{})

    def test_original_example_binding(self):
        self.assertEqual(w.FAULTY,wav80.BASE['scan_rails'])
        self.assertEqual(w.EXAMPLES,wav80.PUBLIC)

    def test_budget_opt_in(self):
        tasks=[dict(id=k,module=v,needs=needs) for (k,v),needs in
               zip(w.MODULES.items(),[[],[],['a','b'],['a','b','c']])]
        spec=dict(wav_prediction='v1',management=dict(verified_source=True),delegation={},
                  routing=dict(profiles=dict(localcoder=dict(kind='ollama',fingerprint=digest(w.PROFILE)))),
                  limits=dict(workers=1,tokens_per_call=512,total_output_tokens=4096,seconds_per_call=300))
        w.validate_design(spec,tasks)
        for case in [dict(limits=dict(spec['limits'],total_output_tokens=2048)),dict(capacity={}),
                     dict(wav_prediction='v2'),dict(routing=dict(profiles={})),dict(management={})]:
            with self.assertRaises(ValueError):
                w.validate_design(dict(spec,**case),tasks)

    def test_timeout_no_transport_retry(self):
        with patch('aura.providers._request',side_effect=TimeoutError) as http:
            with self.assertRaises(TimeoutError):
                providers.propose(dict(ticket='t',brief='x',instructions='x',files={'x.py':'pass'},public_tests={}),w.PROFILE)
            self.assertEqual(http.call_count,1)
