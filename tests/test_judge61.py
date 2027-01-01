"""Regression controls for the v0.6.1 verifier, independent of provider data."""
import hashlib
import json
import unittest
from unittest.mock import MagicMock, patch

from tools import judge61 as judge


class TestJudgment(unittest.TestCase):
    def setUp(self):
        self.public = list(range(6))
        self.private = list(range(6, 24))
        self.misses = {'old': {0, 6, 7}, 'fixed': set(),
                       'regression': {8}, 'incomplete': {6}}

        def measure(name, code, cases):
            self.assertEqual(name, 'fifo')
            self.assertEqual(cases, list(range(24)))
            return [{'status': 'FAIL' if i in self.misses[code] else 'PASS'}
                    for i in cases]

        stub = patch.object(judge, 'measure', side_effect=measure)
        self.measure = stub.start()
        self.addCleanup(stub.stop)

    def assess(self, trial, source='old'):
        return judge.assess('fifo', source, trial, self.public, self.private)

    def repair(self, code):
        return self.assess({'passed': True, 'repair': json.dumps({'source': code})})

    def test_single_lost_pass_outweighs_net_gain(self):
        result = self.repair('regression')
        self.assertEqual(result['status'], 'REGRESSION')
        self.assertEqual(result['raw_delta']['after'], 23)
        self.assertEqual(result['raw_delta']['lost'], ['private/03'])
        self.assertEqual(result['selected'], result['baseline'])
        self.assertEqual(result['selected_delta']['after'], 21)

    def test_private_near_miss_is_incomplete(self):
        result = self.repair('incomplete')
        self.assertEqual(result['status'], 'INCOMPLETE')
        self.assertEqual(result['raw_delta']['after'], 23)
        self.assertEqual(result['raw_delta']['lost'], [])
        self.assertEqual(result['raw_delta']['missing'], ['private/01'])
        self.assertEqual(result['selected'], result['baseline'])

    def test_complete_repair_selects_proposed_source(self):
        result = self.repair('fixed')
        self.assertEqual(result['status'], 'VERIFIED')
        self.assertEqual(result['selected'], judge.digest('fixed'))
        self.assertEqual(result['selected_delta']['after'], 24)
        self.assertEqual(result['selected_delta']['missing'], [])

    def test_denied_diagnosis_prevents_candidate_execution(self):
        result = self.assess({'passed': False})
        self.assertEqual(result['status'], 'DIAGNOSIS_REJECTED')
        self.assertIsNone(result['raw'])
        with self.assertRaisesRegex(ValueError, 'repair before verified diagnosis'):
            self.assess({'passed': False, 'repair': '{"source":"fixed"}'})
        self.assertEqual([call.args[1] for call in self.measure.call_args_list], ['old', 'old'])

    def test_invalid_proposals_do_not_reach_execution(self):
        for reply in ('{"source":"old","source":"fixed"}', '{"source":"fixed","extra":1}',
                      '{"source":false}', '{"source":', '[]'):
            with self.subTest(reply=reply):
                result = self.assess({'passed': True, 'repair': reply})
                self.assertEqual(result['status'], 'INVALID_REPLY')
                self.assertIsNone(result['raw_delta'])
                self.assertEqual(result['selected'], result['baseline'])
        self.assertTrue(all(call.args[1] == 'old' for call in self.measure.call_args_list))

    def test_requires_public_failure_and_full_inventory(self):
        with self.assertRaisesRegex(ValueError, 'passing baseline'):
            self.assess({'passed': False}, source='incomplete')
        for public, private in ((self.public[:-1], self.private), (self.public, self.private[:-1])):
            with self.assertRaisesRegex(ValueError, 'wrong inventory'):
                judge.score('fifo', 'old', public, private)


class TestTraceIntegrity(unittest.TestCase):
    def test_only_first_numeric_divergence_unlocks_repair(self):
        source = 'def playout(arrivals, capacity, period):\n    return [0, 1, 2]'
        examples = [[[[0, 3, 4], 8, 2], [0, 3, 4]]]
        measured = [{'status': 'FAIL', 'actual': [0, 1, 2]}]
        cert = ([2], 'A', 1, 1, 3)
        answer = dict(line=2, cause='A', tick=1, observed=1, expected=3)
        with patch.object(judge, 'measure', return_value=measured), \
                patch.dict(judge.CERT, fifo=cert), patch.object(judge.draft, 'PUBLIC', MagicMock()):
            task = judge.validate('fifo', source, examples)
            self.assertTrue(judge.match.gate(task, json.dumps(answer)))
            for alteration in [dict(cause='B'), dict(tick=True), dict(line=1),
                               dict(tick=2, observed=2, expected=4), dict(source='fixed')]:
                self.assertFalse(judge.match.gate(task, json.dumps({**answer, **alteration})))
            for bad in [([3], 'A', 1, 1, 3), ([2], 'A', 2, 2, 4),
                        ([2], 'A', 1, 0, 3), ([2], 'A', 1, 1, 4)]:
                with self.subTest(certificate=bad), patch.dict(judge.CERT, fifo=bad):
                    with self.assertRaisesRegex(ValueError, 'wrong trace certificate'):
                        judge.validate('fifo', source, examples)

    def test_replay_and_public_pack_checked_before_oracle(self):
        pack, private = MagicMock(), MagicMock()
        with patch.object(judge.match, 'verify', side_effect=ValueError('receipt')) as verify, \
                patch.object(judge, 'public_pack', return_value={}) as original:
            with self.assertRaisesRegex(ValueError, 'receipt'):
                judge.grade(None, pack, '3b', None, 'closure', private)
            original.assert_not_called()
            verify.side_effect = None
            verify.return_value = ({}, {})
            pack.read_bytes.return_value = b'{"changed":true}'
            with self.assertRaisesRegex(ValueError, 'public project mismatch'):
                judge.grade(None, pack, '3b', None, 'closure', private)
            private.read_bytes.assert_not_called()

    def test_oracle_and_gate_rechecked_before_assessment(self):
        pack, private, public = MagicMock(), MagicMock(), MagicMock()
        blob = b'{"fifo":[]}'
        public.__truediv__.return_value.read_bytes.return_value = blob
        original = dict(order=['fifo'], private=hashlib.sha256(blob).hexdigest(),
                        tasks={'fifo': {'source': 'old', 'accepted': []}})
        pack.read_bytes.return_value = judge.match.encoded(original)
        entries = {'fifo': {'passed': True, 'diagnosis': '{}'}}
        with patch.object(judge.match, 'verify', return_value=({}, entries)), \
                patch.object(judge, 'public_pack', return_value=original), \
                patch.object(judge.draft, 'PUBLIC', public), patch.object(judge, 'assess') as assess:
            private.read_bytes.return_value = blob + b' '
            with self.assertRaisesRegex(ValueError, 'oracle mismatch'):
                judge.grade(None, pack, '3b', None, 'closure', private)
            private.read_bytes.return_value = blob
            with self.assertRaisesRegex(ValueError, 'wrong gate'):
                judge.grade(None, pack, '3b', None, 'closure', private)
            assess.assert_not_called()


if __name__ == '__main__':
    unittest.main()
