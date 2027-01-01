"""Offline diagnosis and single-correction fixtures. Never contact a model."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import unittest

from aura import row810, row89, row88
from aura.engineering import digest
from tests.test_row89 import FAILED
from tests.test_row88 import fixture as correct
from tools.row_campaign import initialize_controls
from tools.trial810 import ReviewTrial,comparison

WEAK={'symptom':'The trace contains only one call.', 'cause':'The second group was skipped.'}
REVIEW=dict(condition_line=7,skip_when=False,calls=[0,1,1,1,0,0],changed_bytes=[0,17,17,17,0,0])
KEYS=['condition_line','skip_when']
NOTES={k:REVIEW[k] for k in KEYS}


def fixture(arm,role,turn):
    assert arm=='row' and turn==1
    if role=='reviewer':
        return REVIEW
    assert role=='developer'
    return correct(arm,'code',turn)


class Collaboration(unittest.TestCase):
    def setUp(self):
        self.record=dict(source=FAILED,required=[[0,1],[0,0]],observed=[[0,1]],output=[64,0])
        self.review=row810.request('review',self.record)
        self.code=row810.request('code',self.record,REVIEW)
        self.first=dict(slot='review',role='reviewer',turn=1,status='OK',decision='VERIFIED',diagnosis_sha256=digest(REVIEW),
                        request_sha256=sha256(self.review).hexdigest(),handoff_sha256=digest(NOTES),
                        prompt=300,generated=30,seconds=2,timeout=300)
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)/'job'
        initialize_controls(self.root.parent/'history')
        m=patch('tools.trial85.providers._request')
        call=m.start()
        self.addCleanup(m.stop)
        self.addCleanup(call.assert_not_called)

    def exercise(self,worker):
        job=ReviewTrial(self.root,self.root.parent,'row',fixture=worker,campaign=self.root.parent/'history')
        with patch('tools.trial87.evidence',return_value={}),patch('tools.trial89.rejection',return_value=self.record),patch('tools.trial810.verify_previous'),patch.object(job,'verify_join',side_effect=ValueError('verifier stop')):
            result=job.run()
        self.assertEqual(result['usage']['calls'],0)
        self.assertFalse((self.root/'product').exists())
        return result

    def test_isolated_chats(self):
        a,b=map(json.loads,(self.review,self.code))
        for obj in [a,b]:
            self.assertEqual([v['role'] for v in obj['messages']],['system','user'])
            self.assertEqual(obj['messages'][1]['content'].count(FAILED),1)
        self.assertNotIn('"condition_line":7',a['messages'][1]['content'])
        self.assertIn('"condition_line":7',b['messages'][1]['content'])
        self.assertNotIn('changed_bytes',b['messages'][1]['content'])
        self.assertNotIn('[0,17,17,17,0,0]',str(b))
        self.assertNotIn(a['messages'][0]['content'],str(b))
        self.assertEqual(a['model'],b['model'])
        self.assertEqual(b['options']['num_predict'],384)
        self.assertEqual(a['options']['num_predict'],128)

    def test_pin_prior_request(self):
        self.assertEqual(sha256(row89.request(self.record)).hexdigest(),row89.REQUEST)
        with self.assertRaises(ValueError):row810.request('review',dict(self.record,source=FAILED+' '))

    def test_verbatim_fields_only(self):
        self.assertEqual(row810.select(self.record,REVIEW,KEYS),NOTES)
        for keys in [['other'],KEYS[::-1],KEYS*2,KEYS[:1],list(REVIEW)]:
            with self.assertRaises(ValueError):row810.select(self.record,REVIEW,keys)

    def test_advice_withheld(self):
        for text in ['Replace this code','Use something else','def f(): pass','You should edit it.','two\nlines']:
            with self.assertRaises(ValueError):
                row810.request('code',self.record,dict(REVIEW,cause=text))

    def test_empty_notes(self):
        for missing in [None,{},WEAK,NOTES]:
            with self.assertRaises(ValueError):row810.request('code',self.record,missing)

    def test_size_limits(self):
        for value in ['a'*321,'é'*160,[0]*1024]:
            with self.assertRaises(ValueError):row810.request('code',self.record,dict(REVIEW,calls=value))

    def test_order(self):
        for prior in [[],[self.first]*2]:
            with self.assertRaises(ValueError):row810.reserve('code',prior,5,self.code,self.record,REVIEW)
        with self.assertRaises(ValueError):row810.reserve('review',[self.first],5,self.review,self.record)

    def test_receipts(self):
        for key,value in [('role','developer'),('slot','code'),('turn',True),('turn',2),('decision','OK'),
                          ('seconds',True),('timeout',True),('generated',129),('prompt',0),('handoff_sha256','other')]:
            with self.assertRaises(ValueError):
                row810.reserve('code',[dict(self.first,**{key:value})],5,self.code,self.record,REVIEW)

    def test_budget(self):
        self.assertEqual(row810.reserve('review',[],0,self.review,self.record),300)
        self.assertEqual(row810.reserve('code',[self.first],719,self.code,self.record,REVIEW),1)
        for value in [True,float('nan'),float('inf'),-1,720]:
            with self.assertRaises(ValueError):row810.reserve('review',[],value,self.review,self.record)

    def test_exact_bytes(self):
        with self.assertRaises(ValueError):row810.reserve('code',[self.first],4,self.code+b' ',self.record,REVIEW)
        with self.assertRaises(ValueError):row810.request('review',self.record,REVIEW)

    def test_identical_stop(self):
        def unchanged(arm,role,turn):
            return REVIEW if role=='reviewer' else {'encode_row.py':FAILED}
        r=self.exercise(unchanged)
        self.assertEqual([v['decision'] for v in r['rows']],['VERIFIED','UNCHANGED_REJECT'])
        self.assertTrue(json.loads((self.root/'equality.json').read_text())['identical'])
        self.assertFalse((self.root/'drafts/code/files').exists())
        self.assertFalse((self.root/'inspection/code.json').exists())

    def test_changed_requires_verifier(self):
        r=self.exercise(fixture)
        self.assertEqual(r['rows'][1]['decision'],'INDEPENDENT_REJECT')
        self.assertFalse(json.loads((self.root/'equality.json').read_text())['identical'])
        self.assertEqual(json.loads((self.root/'handoff.json').read_text()),NOTES)

    def test_tampered_handoff(self):
        def changed(*args):
            if args[1]=='developer':(self.root/'handoff.json').write_text('{}')
            return fixture(*args)
        self.assertIn('review evidence changed',self.exercise(changed)['reason']['repair'])

    def test_unadmitted(self):
        r=self.exercise(lambda *_:dict(REVIEW,cause='Replace the body'))
        self.assertEqual(r['usage']['requests'],1)
        self.assertFalse((self.root/'calls/code').exists())

    def test_no_proposed_patch(self):
        with self.assertRaises(ValueError):row810.select(self.record,dict(REVIEW,patch='x'),KEYS)
        with self.assertRaises(ValueError):comparison(FAILED,{'other.py':FAILED})

    def test_no_live(self):
        with self.assertRaises(ValueError):ReviewTrial(self.root,self.root.parent,'row')
