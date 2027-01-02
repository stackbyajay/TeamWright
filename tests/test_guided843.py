"""Release controls for public selection, abstention and independent recheck."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aura import guided_repair as g
from aura.engineering import digest


def packet(draft='x - 1', proposal='x', expected=1):
    return dict(draft='def solve(x): return ' + draft,
                proposal='def solve(x): return ' + proposal,
                public=[[[8], 8 + expected]], probes=[[[0], expected], [[-3], -3 + expected]])


class GuidedRepair(unittest.TestCase):
    def select(self, data):
        return g.select(data, trusted=True)

    def test_minimum_probe_and_replayed_repair(self):
        data = packet()
        receipt = self.select(data)
        self.assertEqual(receipt['counterexample'],
                         dict(group='probe', args=[0], expected=1, observed=-1,
                              assertion='assert solve(0) == 1'))
        self.assertEqual(receipt['status'], 'PUBLIC_ONLY')
        self.assertEqual(receipt['source'], 'def solve(x): return x + 1')
        self.assertEqual(receipt['candidates'][0]['result']['runs'], 2)
        self.assertEqual(receipt['original']['failed'], [0, 1, 2])
        hidden = [[[7], 8], [[-7], -6]]
        result = g.verify(data, receipt, hidden, receipt_id=digest(receipt),
                          hidden_id=digest(hidden), trusted=True)
        self.assertEqual(result['status'], 'PASS')

    def test_no_search_arm_has_same_public_observations(self):
        data = packet()
        direct = g.select(data, search=False, trusted=True)
        assisted = self.select(data)
        self.assertEqual(direct['status'], 'HOLD')
        self.assertEqual(direct['candidates'], [])
        for key in ('original', 'proposed', 'counterexample', 'packet_id'):
            self.assertEqual(direct[key], assisted[key])

    def test_passing_draft_takes_priority_even_when_proposal_passes(self):
        data = packet(draft='x + 1', proposal='x + 1 if x != 7 else x')
        result = self.select(data)
        self.assertEqual(result['reason'], 'preserved')
        self.assertEqual(result['source'], data['draft'])
        self.assertIsNone(result['counterexample'])
        self.assertFalse(result['candidates'])

    def test_private_failure_is_never_repaired_with_the_private_answer(self):
        data = packet(proposal='x + 1 if x != 7 else x')
        receipt = self.select(data)
        self.assertEqual(receipt['reason'], 'proposal')
        hidden = [[[7], 8]]
        result = g.verify(data, receipt, hidden, receipt_id=digest(receipt),
                          hidden_id=digest(hidden), trusted=True)
        self.assertEqual((result['status'], result['private']['failed']), ('HOLD', [0]))
        self.assertEqual(receipt['source'], data['proposal'])

    def test_ambiguous_repairs_preserve_both_outcomes(self):
        data = packet('int(x >= 0 and x >= 0)', '0')
        data.update(public=[[[0], 0]], probes=[[[1], 1], [[-1], 0]])
        result = self.select(data)
        self.assertEqual((result['status'], result['reason']), ('HOLD', 'ambiguous'))
        self.assertIsNone(result['source'])
        self.assertEqual(len(result['candidates']), 2)

    def test_out_of_scope_and_exhausted_search_hold(self):
        for expr in ('x * 2', 'x - 2', 'x' + ' + 2' * 17):
            with self.subTest(expr=expr):
                result = self.select(packet(draft=expr))
                self.assertEqual(result['status'], 'HOLD')
                self.assertIsNone(result['source'])

    def test_reject_silent_type_coercion_and_separate_exceptions(self):
        for source, kind in [('x == 0', 'invalid'), ('1 // x', 'exception')]:
            raw = self.select(packet(proposal=source))['proposed']
            self.assertEqual(raw['status'], 'ERROR')
            self.assertEqual(raw['outcomes'][1][0], kind)
            self.assertFalse(set(raw['failed']) & set(raw['errors']))
        with self.assertRaisesRegex(ValueError, 'draft execution error'):
            self.select(packet(draft='1 // x'))

    def test_shape_and_public_boundary_precede_execution(self):
        data = packet()
        with patch.object(g.trial_sandbox, 'run') as run:
            with self.assertRaises(ValueError):
                g.select(data)
            for change in [dict(hidden=[]), dict(probes=data['public']),
                           dict(public=[[[True], 0]]), dict(probes=[[[3, 4], 5]]),
                           dict(probes=[[[1], False]]), dict(public=[]),
                           dict(draft='def solve(x): return open("anything")'),
                           dict(draft='def solve(x=0): return x')]:
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.select(dict(data, **change))
            run.assert_not_called()

    def test_hidden_pin_overlap_and_tamper_rejected(self):
        data = packet()
        receipt = self.select(data)
        hidden = [[[9], 10]]
        altered = copy.deepcopy(receipt)
        altered['source'] = data['draft']
        for r, rid, h, hid in [(altered, digest(receipt), hidden, digest(hidden)),
                               (altered, digest(altered), hidden, digest(hidden)),
                               (receipt, digest(receipt), hidden, '0' * 64),
                               (receipt, digest(receipt), data['public'], digest(data['public']))]:
            with self.assertRaises(ValueError):
                g.verify(data, r, h, receipt_id=rid, hidden_id=hid, trusted=True)

    def test_no_fallback_on_incomplete_or_inconsistent_results(self):
        good = json.dumps([['integer', 1]] * 3)
        for seq in [[(125, '', 'unavailable')], [(0, '[]', '')], [(0, good, 'noise')],
                    [(0, good, ''), (0, good.replace('1', '2'), '')],
                    [(0, good.replace('1', 'true'), '')]]:
            with patch.object(g.trial_sandbox, 'run', side_effect=seq), self.assertRaises(ValueError):
                self.select(packet())

    def test_cli_select_and_verify(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)
            (p / 'packet.json').write_text(json.dumps(packet()))
            cmd = [sys.executable, '-BS', '-m', 'aura.guided_repair', str(p/'packet.json'),
                   '--trusted-code']
            raw = subprocess.check_output(cmd)
            (p / 'receipt.json').write_bytes(raw)
            hidden = [[[10], 11]]
            (p / 'held.json').write_text(json.dumps(hidden))
            result = subprocess.check_output(cmd + ['--verify', str(p/'receipt.json'),
                digest(json.loads(raw)), str(p/'held.json'), digest(hidden)])
            self.assertEqual(json.loads(result)['status'], 'PASS')

    def test_reject_encoding_mismatch_and_nested_definitions_before_run(self):
        with patch.object(g.trial_sandbox, 'run') as run:
            for draft in ('# coding: latin-1\ndef solve(x): return x',
                          'def solve(x):\n    def second(): return 0\n    return x',
                          'def solve(x):\n    def min(): return 0\n    return x'):
                with self.subTest(source=draft), self.assertRaises(ValueError):
                    self.select(dict(packet(), draft=draft))
            run.assert_not_called()

    def test_hold_preserves_hidden_pin_without_scoring(self):
        data = packet('x * 2')
        record = self.select(data)
        hidden = [[[4], 5]]
        result = g.verify(data, record, hidden, receipt_id=digest(record),
                          hidden_id=digest(hidden), trusted=True)
        self.assertEqual(result['hidden_id'], digest(hidden))
        self.assertEqual(result['private']['status'], 'NOT_RUN')
