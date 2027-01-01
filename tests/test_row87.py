"""Public unit fixtures. No Ollama requests."""
import ast
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import row87 as r
from aura.engineering import digest
from tools.trial87 import RowTrial, trace_matches
from tools.trace87 import collect

SAMPLE="""def encode_row(row, cutoff):
    groups = ink_bits(row, cutoff)
    return [pack_byte(groups[i:i+8]) for i in range(0, len(groups), 8)]
"""
PREDICT={'calls':[[0,1],[0,0]], 'returns':[64,0]}


def fixture(arm, role, turn):
    assert arm=='row' and turn==1
    if role=='plan': return PREDICT
    assert role=='code'
    return {r.ROW:SAMPLE}


class Row(unittest.TestCase):
    def setUp(self):
        self.plan=r.request('plan')
        self.code=r.request('code',PREDICT)
        self.receipt=dict(slot='plan',status='OK',decision='VERIFIED',seconds=1,timeout=300,
                          request_sha256=sha256(self.plan).hexdigest(),
                          prediction_sha256=digest(PREDICT),prompt=222,generated=33)

    def test_public_observation(self):
        self.assertEqual(r.expected(),PREDICT)
        self.assertTrue(trace_matches(collect(SAMPLE),PREDICT))

    def test_bad_prediction(self):
        for obj in (None,{},dict(PREDICT,returns=[64]),dict(PREDICT,returns=[64,False]),
                    dict(PREDICT,calls=[[False,True],[0,0]]),dict(PREDICT,calls=[[0,1,0,0]]),
                    dict(PREDICT,extra=1),dict(PREDICT,returns=[64.0,0])):
            with self.assertRaises(ValueError): r.request('code',obj)

    def test_no_answer_in_first_phase(self):
        user=json.loads(self.plan)['messages'][1]['content']
        for val in ('[64,0]','[[0,1],[0,0]]','def encode_row','original files'):
            self.assertNotIn(val,user)

    def test_handoff(self):
        user=json.loads(self.code)['messages'][1]['content']
        self.assertIn('{"calls":[[0,1],[0,0]],"returns":[64,0]}',user)
        self.assertNotIn('current_byte',user)
        self.assertNotIn('bits.extend',user)

    def test_budget(self):
        self.assertLessEqual(r.token_bound(self.plan)+r.token_bound(self.code)+sum(r.LIMITS.values()),4096)
        self.assertEqual(r.reserve('plan',[],0,self.plan),300)
        self.assertEqual(r.reserve('code',[self.receipt],411,self.code,PREDICT),9)

    def test_malformed_clock(self):
        for t in (-1,420,True,float('nan'),float('inf')):
            with self.assertRaises(ValueError): r.reserve('plan',[],t,self.plan)

    def test_no_repeat(self):
        with self.assertRaises(ValueError): r.reserve('plan',[self.receipt],2,self.plan)
        for rows in [[],[self.receipt]*2]:
            with self.assertRaises(ValueError): r.reserve('code',rows,5,self.code,PREDICT)

    def test_bad_history(self):
        for change in [dict(decision='REJECT'),dict(status='INCOMPLETE'),dict(prompt=None),dict(generated=129),
                       dict(slot='code'),dict(seconds=6),dict(seconds=True),dict(prediction_sha256='other')]:
            with self.assertRaises(ValueError):
                r.reserve('code',[dict(self.receipt,**change)],5,self.code,PREDICT)

    def test_changed_request(self):
        for body in [self.plan,bytearray(self.code),self.code+b' ']:
            with self.assertRaises(ValueError):r.reserve('code',[self.receipt],2,body,PREDICT)

    def test_unchanged_worker(self):
        inner=ast.parse(r.assemble(SAMPLE)).body[0].body[0]
        self.assertEqual(ast.dump(inner),ast.dump(ast.parse(SAMPLE).body[0]))

    def test_indentation_change_rejected(self):
        with self.assertRaises(ValueError):
            r.assemble('def encode_row(row, cutoff):\n    return """A\nB"""')

    def test_unrelated_source(self):
        for val in ['pass',SAMPLE+'pass',SAMPLE.replace('row, cutoff','row, cutoff=128'),
                    SAMPLE.replace('encode_row','encode_rows'),SAMPLE+'    import sys\n',
                    SAMPLE.replace('groups =','groups = rows or ')]:
            with self.assertRaises((SyntaxError,ValueError)):r.assemble(val)

    def test_empty_and_order(self):
        env={}
        exec(r.assemble('def encode_row(row, cutoff):\n    return [len(row)]+row+[cutoff]'),env)
        self.assertEqual(env['encode_rows']([],64),[])
        self.assertEqual(env['encode_rows']([[],[]],3),[0,3,0,3])
        self.assertEqual(env['encode_rows']([[2],[1]],5),[1,2,5,1,1,5])

    def test_skipped_packer(self):
        manual='def encode_row(row, cutoff):\n    return [sum(b<<(7-i) for i,b in enumerate(ink_bits(row,cutoff)))]'
        actual=collect(manual)
        self.assertEqual(actual['output'],[64,0])
        self.assertFalse(trace_matches(actual,PREDICT))

    def test_padding_rejected(self):
        actual=collect(SAMPLE.replace('groups[i:i+8]','groups[i:i+8]+[0]*6'))
        self.assertEqual(actual['output'],[64,0])
        self.assertFalse(trace_matches(actual,PREDICT))

    def test_no_live_mode(self):
        with TemporaryDirectory() as d, self.assertRaises(ValueError):
            RowTrial(d,d,'row')

    def test_bad_plan_stops_before_code(self):
        with TemporaryDirectory() as d,patch('tools.trial87.evidence',return_value={}) as evidence,patch('tools.trial85.providers._request') as send:
            obj=RowTrial(Path(d)/'job',d,'row',fixture=lambda *_:dict(PREDICT,returns=[64]))
            result=obj.run()
            self.assertEqual(result['status'],'BLOCKED')
            self.assertEqual(result['rows'][0]['decision'],'PLAN_REJECT')
            self.assertEqual(result['usage']['requests'],1)
            self.assertFalse((obj.root/'calls/code').exists())
            self.assertFalse((obj.root/'product').exists())
            evidence.assert_called_once_with(obj.prior)
            send.assert_not_called()
