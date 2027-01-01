"""Controlled exercises and transport fixtures. Never start a real model."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import recovery59 as r
from aura.engineering import digest

J = dict(file='small.py', signature=['inc','n'], brief='Require exact Python ints or raise ValueError.',
         ids=['test_small.Example.test_simple'],source='def inc(n): return n',
         tests={'test_small.py':'''import unittest
from small import inc
class Example(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(inc(3),4)
'''})
GOOD = 'def inc(n):\n    if type(n) is not int: raise ValueError\n    return n+1'
WEAK = 'def inc(n): return n+1'


def answer(code,output=30):
    text = json.dumps({'source':code}) if code else '{}'
    return r.wire.parse('ollama',dict(model=r.wire.OLLAMA_MODEL,prompt_eval_count=130,
        prompt_eval_cached_count=0,eval_count=output,done=True,done_reason='stop',
        message={'role':'assistant','content':text}))


class Policy(unittest.TestCase):
    def test_exact_integer_diagnostics_separate(self):
        row = r._assess(J,WEAK)
        self.assertEqual(row['original'],{J['ids'][0]:'PASS'})
        self.assertFalse(row['passes'])
        self.assertIn('FAIL',row['exact'].values())
        self.assertTrue(r._assess(J,GOOD)['passes'])

    def test_do_not_run_without_public_failure(self):
        with patch.object(r,'_dispatch',side_effect=AssertionError('unexpected call')):
            with self.assertRaisesRegex(ValueError,'failure absent'):
                r._recover(None,'one',dict(J,source=GOOD))

    def test_prompt_omits_old_source_and_private_material(self):
        prompt = r._prompt(dict(J,private='hidden marker'),r._assess(J,J['source']))
        self.assertIn('inc(3) -> 4 [FAIL]',prompt)
        self.assertNotIn(J['source'],prompt)
        self.assertNotIn('hidden marker',prompt)

    def test_cannot_substitute_unapproved_case(self):
        with self.assertRaises(ValueError):
            r.manifest({'jobs':{'one':J}})


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = self.root/'job'
        self.job.mkdir()
        self.collection = self.job/'collection'
        public = {'jobs':{'one':J},'queue':'closed'}
        self.enterContext(patch.object(r,'PUBLIC',digest(public)))
        plan = r.manifest(public)
        r.records._write(self.job/'plan.json',plan)
        r.records._write(self.job/'public.json',public)
        self.approval = digest([plan,str(self.job.resolve())])
        self.identity = self.enterContext(patch.object(r.comparison,'_identity'))
        self.ask = self.enterContext(patch.object(r.wire,'request',return_value=answer(GOOD)))

    def test_first_pass_replays_without_network(self):
        closed = r.collect(self.job,self.approval)
        self.assertEqual(closed['calls'],1)
        result,files,rows = r.verify(self.job,closed['closure'])
        self.assertEqual(result,closed)
        self.assertEqual(files,{'small.py':GOOD})
        self.assertEqual(rows['one']['decision'],'PUBLIC_PASS')
        self.assertEqual(self.ask.call_count,1)
        self.assertEqual(self.identity.call_count,1)

    def test_only_one_correction_allowed(self):
        self.ask.return_value = answer(WEAK)
        closed = r.collect(self.job,self.approval)
        self.assertEqual(closed['calls'],2)
        self.assertEqual(r.records.read(self.collection/'selected.json'),{'small.py':J['source']})

    def test_new_public_evidence_then_recovery(self):
        self.ask.side_effect = [answer(WEAK),answer(GOOD)]
        result = r.collect(self.job,self.approval)
        self.assertEqual(result['candidate'],digest({'small.py':GOOD}))
        self.assertIn('Exact integer validation failed',self.ask.call_args_list[1].args[1])

    def test_invalid_response_stops_owner(self):
        self.ask.return_value = answer(None)
        closed = r.collect(self.job,self.approval)
        self.assertEqual(closed['calls'],1)
        self.assertEqual(closed['candidate'],digest({'small.py':J['source']}))

    def test_wrong_approval_or_location(self):
        with self.assertRaisesRegex(ValueError,'wrong approval'):
            r.collect(self.job,'0'*64)
        moved = self.job.rename(self.root/'other')
        with self.assertRaisesRegex(ValueError,'wrong approval'):
            r.collect(moved,self.approval)
        self.identity.assert_not_called()
        self.ask.assert_not_called()

    def test_changed_plan_during_dispatch(self):
        def change(*args):
            (self.job/'plan.json').write_text('{}')
            return answer(J['source'])
        self.ask.side_effect = change
        with self.assertRaisesRegex(ValueError,'changed code'):
            r.collect(self.job,self.approval)
        self.assertEqual(self.ask.call_count,1)
        self.assertFalse((self.collection/'closed.json').exists())

    def test_changed_reservation_during_dispatch(self):
        def change(*args):
            (self.collection/'one-1.start').write_text('{}')
            return answer(WEAK)
        self.ask.side_effect = change
        with self.assertRaisesRegex(ValueError,'reserved evidence'):
            r.collect(self.job,self.approval)
        self.assertEqual(self.ask.call_count,1)

    def test_wrong_reference_stops_before_history(self):
        r.collect(self.job,self.approval)
        with patch.object(r.project59,'history',side_effect=AssertionError('private oracle opened')):
            with self.assertRaisesRegex(ValueError,'unknown closure'):
                r.grade(None,None,self.job,'0'*64)

    def test_no_restart_after_transport_failure(self):
        self.ask.side_effect = r.wire.Stop('TIMEOUT')
        with self.assertRaises(r.wire.Stop):
            r.collect(self.job,self.approval)
        self.assertTrue((self.collection/'STOP.json').exists())
        with self.assertRaises(FileExistsError):
            r.collect(self.job,self.approval)
        self.assertEqual(self.ask.call_count,1)

    def test_meters_stop_at_approved_limit(self):
        self.ask.return_value = answer(GOOD,output=769)
        with self.assertRaisesRegex(ValueError,'invalid usage'):
            r.collect(self.job,self.approval)
        self.assertTrue((self.collection/'STOP.json').exists())
        self.assertEqual(self.ask.call_count,1)

    def test_changed_selected_source_cannot_replay(self):
        proof = r.collect(self.job,self.approval)
        (self.collection/'selected.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'receipt mismatch'):
            r.verify(self.job,proof['closure'])
