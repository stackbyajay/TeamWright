"""Offline tests of public measurements, matched conditions and fixed repair scope."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import feedback85 as f, label84 as h
from aura.queue import validate
from tools.trial85 import Trial


class Feedback(unittest.TestCase):
    def test_combined(self):
        self.assertEqual(f.measure()['together'],{'pack_byte':[[0,1,0,0]], 'output':[64]})

    def test_separate(self):
        self.assertEqual(f.measure()['one_row_at_a_time'],
                         [{'pack_byte':[[0,1]],'output':[64]}, {'pack_byte':[[0,0]],'output':[0]}])

    def test_record_calls_independently(self):
        events = []
        def record(batch):
            events.append(batch)
            return events
        source = [[2,3],[4,5]]
        result = f.contrast(source,record)
        self.assertEqual(result['together'],[source])
        self.assertEqual(events,[source,[[2,3]],[[4,5]]])
        events[0].clear()
        self.assertEqual(source,[[2,3],[4,5]])

    def test_input_preserved(self):
        data = [[0],[1]]
        with self.assertRaises(ValueError):
            f.contrast(data,lambda rows:rows[0].append(1))
        self.assertEqual(data,[[0],[1]])

    def test_minimum_batch(self):
        for rows in (None, [], [[3]]):
            with self.assertRaises(ValueError):
                f.contrast(rows,len)

    def test_modified_baseline(self):
        with tempfile.TemporaryDirectory() as d:
            for name,text in f.baseline().items():
                (Path(d)/name).write_bytes(text.encode())
            with patch.object(f,'ROOT',Path(d)):
                for name in f.PINS:
                    p=Path(d)/name
                    original=p.read_bytes()
                    p.write_bytes(original+b'\n')
                    with self.assertRaises(ValueError):
                        f.request('standard')
                    p.write_bytes(original)

    def test_bypassed_packer(self):
        altered=f.baseline()
        altered['encode_rows.py']=altered['encode_rows.py'].replace('pack_byte(group)','64')
        with patch.object(f,'baseline',return_value=altered), self.assertRaises(ValueError):
            f.measure()

    def test_false_equivalence(self):
        altered=f.baseline()
        altered['encode_rows.py']=altered['encode_rows.py'].replace('pack_byte(group)','pack_byte(group+[0])')
        with patch.object(f,'baseline',return_value=altered), self.assertRaises(ValueError):
            f.measure()

    def test_prior_request(self):
        self.assertEqual(hashlib.sha256(f.request('standard')).hexdigest(), f.CONTROL)

    def test_one_line_difference(self):
        a,b=map(lambda key:json.loads(f.request(key)),f.ARMS)
        target=b['messages'][1]
        lines=target['content'].splitlines()
        marker=lines.pop(-2)
        self.assertEqual(json.loads(marker.split(': ',1)[1]),f.measure())
        target['content']='\n'.join(lines)
        self.assertEqual(a,b)

    def test_profiles(self):
        self.assertEqual(f.profile()['model'],'qwen2.5-coder:7b')
        with patch.dict(h.PROFILE,timeout=301), self.assertRaises(ValueError):
            f.profile()

    def test_deadlines(self):
        for arm in f.ARMS:
            req=f.request(arm)
            self.assertEqual(f.reserve(arm,[],0,req),300)
            self.assertEqual(f.reserve(arm,[],410,req),10)
            for elapsed in (-1,420,True,float('nan'),float('inf')):
                with self.assertRaises(ValueError):
                    f.reserve(arm,[],elapsed,req)

    def test_no_repeat(self):
        for prev in ('INCOMPLETE','PUBLIC_REJECT','ACCEPT'):
            with self.assertRaises(ValueError):
                f.reserve('trace',[dict(status=prev)],3,f.request('trace'))

    def test_wrong_treatment(self):
        with self.assertRaises(ValueError):
            f.reserve('standard',[],0,f.request('trace'))

    def test_unknown_arm(self):
        with self.assertRaises(ValueError):
            f.request('automatic')

    def test_bytes_bound(self):
        for arm in f.ARMS:
            contents=json.loads(f.request(arm))['messages']
            self.assertLessEqual(sum(len(m['content'].encode()) for m in contents)+256,3584)

    def test_queue(self):
        plan=f.mission()
        validate(plan)
        self.assertEqual(list(plan['jobs']),['whole'])
        self.assertEqual(plan['jobs']['whole']['files'],{k:f.baseline()[k] for k in h.START})

    def test_unauthorized_live(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            Trial(d,d,'standard')

    def test_reject_unchanged(self):
        with self.assertRaises(ValueError):
            f.verify_acceptance(dict(status='PASS',previous_sha256=f.PINS,file_sha256=f.PINS),f.PINS)

    def test_reject_wrong_source(self):
        with self.assertRaises(ValueError):
            f.verify_acceptance(dict(status='PASS',previous_sha256=f.PINS,file_sha256=f.PINS),
                                {**f.PINS,'encode_rows.py':'replaced'})
