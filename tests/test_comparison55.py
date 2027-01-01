"""Deterministic offline checks for the trial and its evidence replay."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import comparison as c
from aura.comparison_cases import CASES, REFERENCE
from aura.engineering import digest


def recorded(call):
    complete = {k:v for sources in REFERENCE.values() for k,v in sources.items()}
    text = json.dumps({name:complete[name] for name in call['names']})
    raw = dict(model=c.routing.MODEL, done=True, done_reason='stop', eval_duration=200000000,
               prompt_eval_count=50, prompt_eval_cached_count=0, eval_count=20,
               message=dict(role='assistant', content=text))
    return dict(status='RECEIVED', seconds=1.5, reply=raw)


class Protocol(unittest.TestCase):
    def test_rotation_and_shared_public_prompts(self):
        rows = c.plan()['rounds']
        self.assertEqual(len(rows), 9)
        self.assertEqual([r['arm'] for r in rows],
                         ['solo','fixed','dynamic','fixed','dynamic','solo','dynamic','solo','fixed'])
        self.assertEqual(rows[1]['calls'],rows[2]['calls'])
        for name, case in CASES.items():
            public = case['title']+'\n'+'\n'.join(p['spec'] for p in case['parts'])
            trials = [r for r in rows if r['case']==name]
            self.assertEqual({r['public'] for r in trials},{digest(public)})
            for t in trials:
                for call in t['calls']:
                    user = call['body']['messages'][1]['content']
                    self.assertEqual(user,public+'\nImplement only: '+', '.join(call['names']))
                    self.assertEqual(call['body']['keep_alive'],0)

    def test_equal_limits_for_every_case(self):
        self.assertEqual(c.LIMITS,dict(output=768,combined=8192,seconds=900))
        for trial in c.plan()['rounds']:
            calls = trial['calls']
            self.assertEqual(len(calls),1 if trial['arm']=='solo' else 3)
            self.assertEqual(sum(r['seconds'] for r in calls),900)
            self.assertEqual(sum(r['body']['options']['num_predict'] for r in calls),768)
            self.assertLessEqual(sum(r['tokens']+r['input_bound'] for r in calls),8192)
            for r in calls:
                self.assertEqual(r['body']['model'],'qwen2.5-coder:3b')
                self.assertLessEqual(r['input_bound']+r['tokens'],4096)
        with patch.object(c.paired_model,'bound',return_value=3000):
            with self.assertRaises(ValueError):
                c.plan()

    def test_incomplete_cache_model_or_usage(self):
        call = c.plan()['rounds'][1]['calls'][0]
        raw = recorded(call)['reply']
        for k,v in [('model','other'),('remote_host','elsewhere'),('done',1),('eval_count',True),
                    ('eval_count',257),('prompt_eval_count',call['input_bound']+1),
                    ('prompt_eval_cached_count',1),('prompt_eval_cached_count',False),
                    ('truncated',True),('done_reason','other')]:
            with self.subTest(key=k), self.assertRaises(ValueError):
                c._meter(call,dict(raw,**{k:v}))

    def test_no_manual_extraction_or_truncated_credit(self):
        call = c.plan()['rounds'][1]['calls'][0]
        for bad in ['~~~','{}','{"ring_counts":"x","ring_counts":"y"}',
                    '{"ring_counts":"  "}','{"ring_counts":1}']:
            row = recorded(call)
            row['reply']['message']['content'] = bad
            self.assertEqual(c._answer(call,row),({},'MALFORMED'))
        row = recorded(call)
        row['reply']['done_reason']='length'
        self.assertEqual(c._answer(call,row),({},'TRUNCATED'))

    def test_cold_server_and_pin(self):
        with patch.object(c.benchmark,'_server',return_value=dict(c.IDENTITY,ollama='other')):
            with self.assertRaises(ValueError):
                c._identity()
        known = [dict(name=c.IDENTITY['name'],digest=c.IDENTITY['digest'])]
        with patch.object(c.time,'sleep'), patch.object(c,'_resident',return_value=known):
            with self.assertRaises(ValueError):
                c._cold()
        with patch.object(c,'_resident',return_value=[dict(name='other',digest='x')]):
            with self.assertRaises(ValueError):
                c._cold()

    def test_invalid_transport_usage_or_timeout_never_retries(self):
        call = c.plan()['rounds'][1]['calls'][0]
        for err in [TimeoutError(),ValueError()]:
            with patch.object(c.providers,'_request',side_effect=err) as req:
                self.assertEqual(c._invoke(call)['status'],
                                 'TIMEOUT' if isinstance(err,TimeoutError) else 'ERROR')
                req.assert_called_once()


class Evidence(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(TemporaryDirectory()))
        self.folder=self.root/'trial'
        self.key=c.prepare(self.folder)
        self.enterContext(patch.object(c,'_identity'))
        self.enterContext(patch.object(c,'_resident',return_value=[]))
        self.invoke=self.enterContext(patch.object(c,'_invoke',side_effect=recorded))
        self.enterContext(redirect_stdout(io.StringIO()))

    def collect(self):
        c.run(self.folder,self.key,'yes')
        self.assertEqual(self.invoke.call_count,21)

    def test_approval_is_unique_and_nontransferable(self):
        other = self.root/'other'
        self.assertNotEqual(c.prepare(other),self.key)
        copied = shutil.copytree(self.folder,self.root/'copied')
        for folder,answer in [(other,'yes'),(copied,'yes'),(self.folder,'no'),
                              (self.folder,'yes if cheaper')]:
            with self.assertRaises(ValueError):
                c.run(folder,self.key,answer)
        self.invoke.assert_not_called()

    def test_concurrent_claim_and_consumed_approval(self):
        def execute(_):
            try:
                c.run(self.folder,self.key,'yes')
                return True
            except (ValueError, FileExistsError):
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sum(pool.map(execute,range(2))),1)
        self.assertFalse(execute(None))
        self.assertEqual(self.invoke.call_count,21)

    def test_interruption_leaves_consumed_reservation(self):
        self.invoke.side_effect=KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            c.run(self.folder,self.key,'yes')
        self.assertTrue((self.folder/'00.start').exists())
        with self.assertRaises(ValueError):
            c.run(self.folder,self.key,'yes')
        self.invoke.assert_called_once()
        with self.assertRaises(FileNotFoundError):
            c.verify(self.folder)

    def test_changed_scope_stops_before_first_call(self):
        with patch.dict(c.LIMITS,seconds=600):
            with self.assertRaises(ValueError):
                c.run(self.folder,self.key,'yes')
        self.invoke.assert_not_called()

    def test_portable_verification_and_totals(self):
        self.collect()
        moved=shutil.move(self.folder,self.root/'moved')
        result=c.verify(Path(moved))
        self.assertEqual(result['status'],'COMPLETE')
        self.assertIs(result['control_same_sources'],True)
        for arm,summary in result['arms'].items():
            self.assertEqual((summary['passed'],summary['total'],summary['solved']),(45,45,3))
            self.assertEqual(summary['calls'],3 if arm=='solo' else 9)
            self.assertEqual(summary['input_tokens'],50*summary['calls'])
            self.assertEqual(summary['output_tokens'],20*summary['calls'])
            self.assertEqual(summary['tokens_per_second'],100)
        self.assertTrue(all(r['rating']==10 for r in result['results']))

    def test_two_missing_outputs_are_not_equal_evidence(self):
        self.invoke.side_effect=lambda call:dict(status='ERROR',seconds=0.05,reply=None)
        self.collect()
        score=c.verify(self.folder)
        self.assertIsNone(score['control_same_sources'])
        self.assertEqual(score['status'],'INCONCLUSIVE')
        self.assertTrue(all(a['passed'] is None for a in score['arms'].values()))

    def test_malformed_outputs_keep_denominator(self):
        def bad(call):
            row=recorded(call)
            row['reply']['message']['content']='{}'
            return row
        self.invoke.side_effect=bad
        self.collect()
        score=c.verify(self.folder)
        self.assertIsNone(score['control_same_sources'])
        for summary in score['arms'].values():
            self.assertEqual((summary['passed'],summary['total']),(0,45))

    def test_changed_timestamps_inventory_usage_or_receipts(self):
        self.collect()
        for filename, key, value in [('receipt.json','ended','INVALID'),
                                      ('receipt.json','ended','2000-01-01T00:00:00+00:00'),
                                      ('receipt.json','chain','other'),('01.json','seconds',17),
                                      ('00.start','index',False),('00.json','previous','other'),
                                      ('approved.json','answer','no')]:
            path=self.folder/filename
            original=path.read_text()
            path.write_text(json.dumps(dict(json.loads(original),**{key:value})))
            with self.subTest(name=filename,field=key), self.assertRaises(ValueError):
                c.verify(self.folder)
            path.write_text(original)
        (self.folder/'22.start').touch()
        with self.assertRaises(ValueError):
            c.verify(self.folder)
