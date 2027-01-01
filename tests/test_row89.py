"""Offline checks for correction provenance, request limits and observed calls."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import row87, row88, row89
from tools.trace87 import collect
from tools.trial87 import trace_matches
from tools.trial89 import CorrectionTrial, rejection
from tests.test_row88 import fixture

FAILED = """def encode_row(row, cutoff):
    bits = ink_bits(row, cutoff)
    result = []
    i = 0
    while i < len(bits):
        slice = bits[i:i+8]
        if any(slice):
            result.append(pack_byte(slice))
        else:
            result.append(0)
        i += 8
    return result"""


class Correction(unittest.TestCase):
    def setUp(self):
        self.trace=row88.measure()
        self.observed=collect(FAILED)
        self.public=dict(observed=self.observed,worker_sha256=row89.SOURCE,matched=False,errors=[])
        self.record=row89.feedback(FAILED,self.trace,self.public)
        self.body=row89.request(self.record)
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)/'job'
        send=patch('tools.trial85.providers._request')
        mock=send.start()
        self.addCleanup(send.stop)
        self.addCleanup(mock.assert_not_called)

    def run_fixture(self,worker,*,changed=False):
        job=CorrectionTrial(self.root,self.root.parent,'row',fixture=worker)
        with patch('tools.trial87.evidence',return_value={}),patch('tools.trial89.rejection',return_value=self.record),patch.object(job,'verify_join',side_effect=ValueError('end fixture')) as verify:
            result=job.run()
        self.assertEqual(verify.call_count,int(changed))
        self.assertEqual(result['usage']['calls'],0)
        self.assertFalse((self.root/'product').exists())
        return result

    def test_archived_defect(self):
        self.assertEqual(self.observed['output'],[64,0])
        self.assertEqual(self.observed['calls'],[[0,1]])
        self.assertFalse(trace_matches(self.observed,self.trace))

    def test_only_public_fields(self):
        self.assertEqual(self.record,dict(source=FAILED,required=[[0,1],[0,0]],observed=[[0,1]],output=[64,0]))
        extra=dict(self.public,private='excluded')
        self.assertEqual(row89.feedback(FAILED,self.trace,extra),self.record)

    def test_exact_prompt(self):
        msg=json.loads(self.body)
        self.assertEqual(sha256(self.body).hexdigest(),row89.REQUEST)
        self.assertEqual(msg['messages'][1]['content'].count(FAILED),1)
        self.assertEqual(msg['format'],json.loads(row88.request())['format'])
        self.assertEqual(msg['options'],json.loads(row88.request())['options'])
        self.assertNotIn(fixture('row','code',1)['encode_row.py'],msg['messages'][1]['content'])

    def test_changed_source(self):
        with self.assertRaises(ValueError):row89.feedback(FAILED+'\n',self.trace,self.public)

    def test_changed_context(self):
        for k,v in [('worker_sha256','wrong'),('matched',True),('errors',['other'])]:
            with self.assertRaises(ValueError):row89.feedback(FAILED,self.trace,dict(self.public,**{k:v}))

    def test_no_rejection(self):
        ok=dict(self.observed,calls=self.trace['calls'])
        with self.assertRaises(ValueError):row89.feedback(FAILED,self.trace,dict(self.public,observed=ok))

    def test_missing_archive(self):
        with self.assertRaises(FileNotFoundError):rejection(self.root)

    def test_repeat(self):
        for past in [[{}],[{'status':'OK'}],None,()]:
            with self.assertRaises(ValueError):row89.reserve(past,0,self.body,self.record)

    def test_reserve(self):
        self.assertEqual(row89.reserve([],0,self.body,self.record),300)
        self.assertEqual(row89.reserve([],419,self.body,self.record),1)
        self.assertLessEqual(row87.token_bound(self.body)+384,4096)

    def test_invalid_time(self):
        for elapsed in [True,-1,420,float('inf'),float('nan')]:
            with self.assertRaises(ValueError):row89.reserve([],elapsed,self.body,self.record)

    def test_rewritten_prompt(self):
        for body in [row88.request(),self.body+b' ',bytearray(self.body)]:
            with self.assertRaises(ValueError):row89.reserve([],0,body,self.record)
        altered=dict(self.record,source=FAILED+'\n')
        with self.assertRaises(ValueError):row89.reserve([],0,row89.request(altered),altered)

    def test_no_live_access(self):
        with self.assertRaises(ValueError):CorrectionTrial(self.root,self.root.parent,'row')

    def test_repeated_answer_blocked(self):
        result=self.run_fixture(lambda *_:{row87.ROW:FAILED})
        self.assertEqual(result['usage']['requests'],1)
        self.assertEqual(result['rows'][0]['decision'],'PUBLIC_REJECT')

    def test_changed_feedback_before_inspection(self):
        def altered(*args):
            (self.root/'feedback.json').write_text('{}')
            return fixture(*args)
        result=self.run_fixture(altered)
        self.assertIn('correction context changed',result['reason']['repair'])
        self.assertFalse((self.root/'drafts/code/files').exists())

    def test_accepted_public_example_waits_for_verifier(self):
        result=self.run_fixture(fixture,changed=True)
        self.assertEqual(result['rows'][0]['decision'],'INDEPENDENT_REJECT')
        self.assertEqual(result['usage']['requests'],1)
        self.assertEqual(json.loads((self.root/'feedback.json').read_bytes()),self.record)
