"""Isolated one-call contract and rejection tests. No live network access."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import row87, row88
from tools.trial87 import RowTrial
from tools.trial88 import MeasuredRowTrial
from tests.test_row87 import SAMPLE, PREDICT, fixture as earlier_fixture


def fixture(arm, role, turn):
    assert (arm,role,turn)==('row','code',1)
    return {row87.ROW:SAMPLE}


class Measured(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'row'
        for target in ['tools.trial85.providers._request','tools.trial87.evidence']:
            m=patch(target,return_value={})
            if 'providers' in target:
                self.send=m.start()
            else:
                self.history=m.start()
            self.addCleanup(m.stop)
        self.addCleanup(self.send.assert_not_called)

    def task(self,fun=fixture,cls=MeasuredRowTrial):
        return cls(self.root,self.root.parent,'row',fixture=fun)

    def test_approved_source(self):
        self.assertEqual(row88.measure(),PREDICT)
        self.assertIsNot(row88.measure()['calls'],row88.measure()['calls'])
        self.assertEqual(row88.profile(),row87.profile('code'))
        self.assertEqual(row88.profile()['max_tokens'],384)

    def test_unchanged_except_attribution(self):
        before=row87.request('code',PREDICT)
        self.assertEqual(row88.request(),before.replace(b'Your verified prediction',b'Measured helper trace'))
        self.assertEqual(sha256(row88.request()).hexdigest(),
                         'df9bd52651765449e60d94462ca6a1dfc544f44864a3f4aa0d43711ff89f7359')

    def test_reservation(self):
        body=row88.request()
        self.assertEqual(row88.reserve([],0,body),300)
        self.assertEqual(row88.reserve([],419,body),1)
        self.assertLessEqual(row87.token_bound(body)+384,4096)

    def test_repeat(self):
        for prior in [None,{},[{}],[dict(status='OK',slot='plan')]]:
            with self.assertRaises(ValueError):row88.reserve(prior,1,row88.request())

    def test_invalid_clock(self):
        for v in [False,-1,float('nan'),float('inf'),420,421]:
            with self.assertRaises(ValueError):row88.reserve([],v,row88.request())

    def test_wrong_request(self):
        for v in [row87.request('plan'),row87.request('code',PREDICT),row88.request()+b' ',bytearray(row88.request())]:
            with self.assertRaises(ValueError):row88.reserve([],0,v)

    def test_wrong_trace(self):
        for trace in [dict(PREDICT,returns=[128,192]),dict(PREDICT,returns=[64,False]),dict(PREDICT,calls=[[0,1],[0,1]]),{}]:
            with self.assertRaises(ValueError):row88.check_trace(trace)

    def test_no_prediction_slot(self):
        with self.assertRaises(ValueError):self.task().phase('plan')

    def test_trace_before_one_call(self):
        def inspect_trace(*args):
            self.assertEqual(json.loads((self.root/'trace.json').read_bytes()),PREDICT)
            self.assertFalse((self.root/'calls/plan').exists())
            return {'wrong.py':'no source'}
        result=self.task(inspect_trace).run()
        self.history.assert_called_once()
        self.assertEqual(result['status'],'BLOCKED')
        self.assertEqual(result['usage'],dict(requests=1,calls=0,generated=None,prompt=None))
        self.assertEqual(result['rows'][0]['slot'],'code')
        self.assertIn('wrong source scope',result['reason']['repair'])

    def test_changed_trace_before_dispatch(self):
        job=self.task()
        job.root.mkdir()
        (self.root/'trace.json').write_text('{}')
        with self.assertRaises(ValueError):job.phase('code',PREDICT)
        self.assertEqual(job.rows,[])

    def test_changed_trace_after_dispatch(self):
        def altered(*args):
            (self.root/'trace.json').write_text('{}')
            return fixture(*args)
        result=self.task(altered).run()
        self.assertIn('public trace changed',result['reason']['repair'])
        self.assertFalse((self.root/'drafts/code/files').exists())

    def test_wrong_public_calls(self):
        def omit(*args):
            return {row87.ROW:'def encode_row(row, cutoff):\n    return [64 if row[1]==127 else 0]'}
        result=self.task(omit).run()
        self.assertEqual(result['rows'][0]['decision'],'PUBLIC_REJECT')
        self.assertFalse(json.loads((self.root/'drafts/code/public.json').read_bytes())['matched'])
        self.assertFalse((self.root/'product').exists())

    def test_stops_before_export(self):
        job=self.task()
        with patch.object(job,'verify_join',side_effect=ValueError('test halt')) as verify:
            result=job.run()
        verify.assert_called_once()
        self.assertEqual(result['rows'][0]['decision'],'INDEPENDENT_REJECT')
        self.assertFalse((self.root/'product').exists())
        self.assertEqual((self.root/'drafts/code/encode_row.py').read_text(),SAMPLE)
        self.assertEqual((self.root/'drafts/code/files/encode_rows.py').read_text(),row87.assemble(SAMPLE))

    def test_earlier_prediction_path_preserved(self):
        job=self.task(earlier_fixture,RowTrial)
        with patch.object(job,'verify_join',side_effect=ValueError('test halt')) as verify:
            result=job.run()
        verify.assert_called_once()
        self.assertEqual([r['slot'] for r in result['rows']],['plan','code'])
        self.assertEqual(result['rows'][0]['decision'],'VERIFIED')

    def test_no_unapproved_live(self):
        with self.assertRaises(ValueError):MeasuredRowTrial(self.root,self.root.parent,'row')
