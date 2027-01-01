"""Exercise local request accounting and repair policy with fixtures. Never use a server."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import duel60 as d, trial60 as t

RUNS='''def quiet_runs(samples, threshold, gap, minimum):
    result = []
    left = -1
    right = -1
    for i,x in enumerate(samples):
        if abs(x)>threshold:
            continue
        if left<0 or i-right>gap:
            if left>=0 and right-left>=minimum:
                result.append((left,right))
            left=i
        right=i+1
    if left>=0 and right-left>=minimum:
        result.append((left,right))
    return result'''
BLOCKS='''def mute_blocks(runs, length, keep, block):
    result=[]
    for lo,hi in runs:
        a=(lo+keep+block-1)//block*block
        b=(hi-keep)//block*block
        if a<b:
            result.append((a,b))
    return result'''
ERROR=RUNS.replace('right=i+1','right=i')

def reply(code,*,draft=False,finish='stop',output=88):
    message={'source':code}
    if not draft:
        message['diagnosis']='An exclusive stop should include the preceding sample.'
    return t.wire.parse('ollama',dict(model=t.wire.OLLAMA_MODEL,done=True,done_reason=finish,
        prompt_eval_count=115,prompt_eval_cached_count=25,eval_count=output,
        message=dict(role='assistant',content=json.dumps(message))))

class Records(unittest.TestCase):
    def setUp(self):
        root=self.enterContext(tempfile.TemporaryDirectory())
        self.draft=Path(root)/'draft'
        self.folder=Path(root)/'pair'
        self.ident=self.enterContext(patch.object(t.comparison,'_identity'))
        self.send=self.enterContext(patch.object(t.wire,'request'))
        self.send.side_effect=[reply(ERROR,draft=True),reply(BLOCKS,draft=True)]
        self.permit=t.permit(self.draft,t.seed())

    def generate(self):
        proof,_=t.batch(self.draft,t.seed,approval=self.permit)
        return proof['closure']

    def test_replay_without_dispatch(self):
        ref=self.generate()
        self.send.reset_mock()
        self.ident.reset_mock()
        info,rows=t.batch(self.draft,t.seed,closure=ref)
        self.assertEqual(info['calls'],2)
        self.assertEqual(rows['runs']['meter']['input'],115)
        self.ident.assert_not_called()
        self.send.assert_not_called()

    def test_wrong_destination(self):
        with self.assertRaisesRegex(ValueError,'wrong approval'):
            t.batch(self.folder,t.seed,approval=self.permit)
        self.ident.assert_not_called()

    def test_preflight_both_or_neither(self):
        plan=t.seed()
        plan['prompts']['blocks']='q'*3500
        with self.assertRaisesRegex(ValueError,'prompt exceeds budget'):
            t.batch(self.draft,lambda:plan,approval=t.permit(self.draft,plan))
        self.send.assert_not_called()

    def test_truncated_reply_is_charged(self):
        self.send.side_effect=[reply(RUNS,finish='length',output=512),reply(BLOCKS)]
        closure=self.generate()
        _,answers=t.batch(self.draft,t.seed,closure=closure)
        self.assertEqual(answers['runs']['meter']['output'],512)
        self.assertEqual(answers['runs']['text'],'')

    def test_damaged_reservation_stops_second_request(self):
        def alter(*args):
            (self.draft/'runs.start').write_bytes(b'{}')
            return reply(RUNS)
        self.send.side_effect=alter
        with self.assertRaisesRegex(ValueError,'record set'):
            self.generate()
        self.assertEqual(self.send.call_count,1)
        self.assertTrue((self.draft/'STOP.json').is_file())
        with self.assertRaises(FileExistsError):
            self.generate()

    def test_closed_manifest_and_extra_records(self):
        ref=self.generate()
        (self.draft/'extra').touch()
        with self.assertRaisesRegex(ValueError,'record set'):
            t.batch(self.draft,t.seed,closure=ref)

    def test_receipts_cannot_be_exchanged(self):
        ref=self.generate()
        (self.draft/'runs.reply').write_bytes((self.draft/'blocks.reply').read_bytes())
        with self.assertRaises(ValueError):
            t.batch(self.draft,t.seed,closure=ref)

    def test_passing_baseline_has_no_repair(self):
        self.send.side_effect=[reply(RUNS,draft=True),reply(BLOCKS,draft=True)]
        with self.assertRaisesRegex(ValueError,'no public failure'):
            d.prepare(self.draft,self.generate())

    def test_pair_both_failures_and_order(self):
        self.send.side_effect=[reply(ERROR,draft=True),reply(BLOCKS.replace('a<b','a>b'),draft=True)]
        build,_,_=d.prepare(self.draft,self.generate())
        plan=build()
        self.assertEqual(plan['schedule'],['runs-targeted','runs-rewrite','blocks-rewrite','blocks-targeted'])
        for k in t.NAMES:
            one,two=[plan['prompts'][k+'-'+a].splitlines() for a in t.ARMS]
            self.assertEqual(sum(a!=b for a,b in zip(one,two,strict=True)),1)

    def test_passing_component_frozen_and_raw_recorded(self):
        ref=self.generate()
        build,_,_=d.prepare(self.draft,ref)
        self.assertEqual(build()['failed'],['runs'])
        self.send.side_effect=[reply(RUNS),reply(ERROR)]
        end=d.collect(self.draft,ref,self.folder,t.permit(self.folder,build()))
        self.assertEqual(end['calls'],2)
        result=d.verify(self.draft,ref,self.folder,end['closure'])
        a,b=result['arms']['targeted'],result['arms']['rewrite']
        self.assertEqual(a['modules']['runs']['decision'],'PUBLIC_PASS')
        self.assertEqual(b['modules']['runs']['decision'],'UNCHANGED')
        self.assertEqual(a['selected']['runs.py'],RUNS)
        self.assertEqual(a['selected']['blocks.py'],BLOCKS)
        self.assertEqual(b['selected'],result['baseline'])
        self.assertEqual(b['raw']['runs.py'],ERROR)
        self.assertEqual(self.send.call_count,4)

    def test_bad_closure_stops_before_grading(self):
        ref=self.generate()
        with self.assertRaisesRegex(ValueError,'unknown closure'):
            d.grade(self.draft,ref,self.draft,'0'*64,Path('absent'))
