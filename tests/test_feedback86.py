"""Offline checks of the new assignment, scope, control and one-call policy."""
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import feedback86 as f, feedback85 as prior, label84
from tools.trial85 import Trial
from tools.trial86 import FreshTrial, check_control


class FreshTests(unittest.TestCase):
    def setUp(self):
        self.body = f.request('fresh')
        self.user = json.loads(self.body)['messages'][1]['content']

    def test_exact_deletions(self):
        record = json.loads(prior.request('trace'))
        field = record['messages'][1]
        text = field['content']
        field['content'] = (text[:text.index('Original files:')] +
                            text[text.index('Measured public cases:'):text.index('Your rejected submission:')] +
                            text[text.index('Public mismatches:'):])
        self.assertEqual(self.body, json.dumps(record).encode())

    def test_both_bodies_hidden(self):
        for text in ('def encode_rows(', 'bits.extend(', 'Original files:', 'Your rejected submission:'):
            self.assertNotIn(text, self.user)
        self.assertEqual(self.user.count('def '), 2)

    def test_only_verified_helpers(self):
        for name in ('ink_bits.py', 'pack_byte.py'):
            self.assertEqual(self.user.count(prior.baseline()[name]), 1)
            self.assertNotIn(label84.START[name], self.user)

    def test_public_data_unchanged(self):
        for item in (prior.measure(), label84.public_panel(), [prior.mismatch(prior.measure())]):
            self.assertIn(label84.compact(item), self.user)

    def test_original_contract(self):
        self.assertTrue(self.user.startswith(label84.RULES+'\n'))
        self.assertIn('Replace encode_rows.py only.', self.user)

    def test_different_control_blocked(self):
        for data in (prior.request('standard'), self.body, prior.request('trace')+b' ', None):
            with self.assertRaises(ValueError):
                f.omit_sources(data)

    def test_reproducible_bytes(self):
        self.assertEqual(sha256(self.body).hexdigest(), f.REQUEST)
        self.assertEqual(len(self.body), 2422)

    def test_rejected_hidden_change(self):
        with patch.object(f, 'REQUEST', 'X'), self.assertRaises(ValueError):
            f.request('fresh')

    def test_fresh_only(self):
        for mode in ('standard','trace','',None):
            with self.assertRaises(ValueError):
                f.request(mode)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):
                Trial(d,d,'fresh',fixture=lambda *_: {})
            with self.assertRaises(ValueError):
                FreshTrial(d,d,'trace',fixture=lambda *_: {})

    def test_one_slot_even_on_error(self):
        for reason in ('INCOMPLETE','TIMEOUT','PUBLIC_REJECT','ACCEPT'):
            with self.assertRaises(ValueError):
                f.reserve('fresh',[{'status':reason}],0,self.body)

    def test_no_request_change(self):
        for body in (prior.request('trace'),self.body+b' ',bytearray(self.body)):
            with self.assertRaises(ValueError):
                f.reserve('fresh',[],0,body)

    def test_time_boundary(self):
        self.assertEqual(f.reserve('fresh',[],0,self.body),300)
        self.assertEqual(f.reserve('fresh',[],417.5,self.body),2.5)
        for t in (-1,420,float('nan'),float('inf'),True):
            with self.assertRaises(ValueError):
                f.reserve('fresh',[],t,self.body)

    def test_missing_control(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises((ValueError,OSError)):
            check_control(Path(d))

    def test_live_scope_forbidden_in_tests(self):
        with tempfile.TemporaryDirectory() as d, self.assertRaises(ValueError):
            FreshTrial(d,d,'fresh')

    def test_wrong_control_consumes_no_inference(self):
        with tempfile.TemporaryDirectory() as d, patch('tools.trial85.providers._request') as ask:
            home = Path(d)
            trial = FreshTrial(home/'job',home,'fresh',prior=home/'prior',fixture=lambda *_: {})
            with patch.object(trial,'ask',side_effect=AssertionError) as entry:
                outcome = trial.run()
                entry.assert_not_called()
            ask.assert_not_called()
            self.assertEqual(outcome['status'],'BLOCKED')
            self.assertEqual(outcome['usage']['requests'],0)
            self.assertFalse((home/'job/product').exists())
