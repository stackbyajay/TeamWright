"""Paired state study controls. No network or external provider required."""
from contextlib import redirect_stderr
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import judge63 as j

m = j.m
EXPECTED = {
    'tank': (7, 'C', 1, 3, 4, 'P', 'R'),
    'streak': (8, 'A', 2, 1, 0, 'R', 'Q'),
    'lockout': (7, 'D', 3, 2, 1, 'Q', 'R'),
}


def cert(name):
    return dict(zip(('line', 'cause', 'tick', 'observed', 'expected'), EXPECTED[name][:5], strict=True))


class StateStudy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet, cls.evidence = j.build()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pack = Path(tmp.name) / 'public.json'
        self.pack.write_bytes(m.encoded(self.packet))
        self.folder = self.pack.parent / 'run'

    def test_causal_tick_precedes_output(self):
        for name, case in self.evidence.items():
            self.assertEqual(case['certificate'], cert(name))
            self.assertEqual(case['output_tick'], cert(name)['tick'] + 2)
            main = case['rows'][0]
            self.assertEqual(main['actual'][cert(name)['tick']], main['required'][cert(name)['tick']])
            self.assertNotEqual(main['state'][cert(name)['tick']], main['required_state'][cert(name)['tick']])

    def test_observable_pass_does_not_establish_internal_state(self):
        for name, case in self.evidence.items():
            aux = dict(zip('PQR', case['rows'][1:4], strict=True))
            self.assertEqual([k for k, row in aux.items() if row['status'] == 'FAIL'], [EXPECTED[name][5]])
            latent = aux[EXPECTED[name][6]]
            self.assertEqual(latent['status'], 'PASS')
            self.assertNotEqual(latent['state'], latent['required_state'])

    def test_tool_arm_adds_only_observed_outputs(self):
        for name in EXPECTED:
            predict, tool = [self.packet['tasks'][a + '-' + name] for a in ('predict', 'tool')]
            self.assertEqual({k: v for k, v in tool.items() if k != 'measurements'}, predict)
            a, b = [m.prompt(task, 'diagnosis') for task in (predict, tool)]
            self.assertEqual(a, '\n'.join(line.split(' | output ')[0] for line in b.splitlines()))
            self.assertEqual(b.count(' | output FAIL'), 1)
            self.assertEqual(b.count(' | output PASS'), 2)
            self.assertNotIn(tool['accepted'][0], b)
            self.assertNotIn('certificate', b)
            for record in tool['measurements'].values():
                self.assertEqual(set(record), {'required', 'actual', 'status'})

    def test_repair_prompt_exactly_paired(self):
        for name in EXPECTED:
            a, b = [m.prompt(self.packet['tasks'][arm + '-' + name], 'repair', json.dumps(cert(name)))
                    for arm in ('predict', 'tool')]
            self.assertEqual(a, b)
            self.assertNotIn('Extra inputs', a)

    def test_wrong_state_cannot_be_substituted_with_output(self):
        for name, row in self.evidence.items():
            t = row['output_tick']
            primary = row['rows'][0]
            answer = dict(cert(name), tick=t, observed=primary['actual'][t], expected=primary['required'][t])
            task = self.packet['tasks']['tool-' + name]
            self.assertFalse(m.gate(task, json.dumps(answer)))
            with self.assertRaisesRegex(ValueError, 'unverified'):
                m.prompt(task, 'repair', json.dumps(answer))

    def test_impossible_answer_fails_even_if_committed(self):
        task = self.packet['tasks']['tool-tank']
        for change in ({'tick': 5}, {'line': 0}, {'line': 10}, {'cause': 'a'},
                       {'observed': 4}, {'expected': -1}, {'tick': True}, {'observed': 3.0},
                       {'extra': 1}):
            answer = dict(cert('tank'), **change)
            self.assertFalse(m.gate(dict(task, accepted=[m.digest(answer)]), json.dumps(answer)))

    def test_no_duplicate_answers(self):
        response = '{"line":4,"line":7,"cause":"C","tick":1,"observed":3,"expected":4}'
        self.assertFalse(m.gate(self.packet['tasks']['tool-tank'], response))

    def test_malformed_or_overflowing_json_isolated(self):
        examples = ['{"observed":1e400}', '[', '[]', '{}', '{"tick":true}', 'null']
        trials = {k: dict(passed=False, diagnosis=d) for k, d in zip(m.ORDER63, examples, strict=True)}
        controls = {name: [] for name in EXPECTED}
        case = dict(diagnosed=False, status='DIAGNOSIS_REJECTED', selected_delta=dict(before=5, after=5))
        with patch.object(m, 'verify', return_value=({}, trials)), \
             patch.object(j, 'build', return_value=(self.packet, self.evidence)), \
             patch.object(j, 'preflight', return_value=(controls, controls)), \
             patch.object(j.base, 'assess', side_effect=lambda *_: deepcopy(case)):
            result = j.grade(self.pack, '3b', self.folder, '0' * 64, None)
        self.assertEqual(len(result['projects']), 6)
        self.assertTrue(all(d['attempts'] == d['diagnoses'] == 0 for d in result['arms'].values()))

    def test_no_paid_route(self):
        with patch.object(m, 'request') as request:
            with self.assertRaisesRegex(ValueError, 'local only'):
                m.permit(self.pack, 'gemini', self.folder)
            with self.assertRaisesRegex(ValueError, 'local only'):
                m.collect(self.pack, 'gemini', self.folder, '0' * 64)
            request.assert_not_called()
            self.assertFalse(self.folder.exists())

    def test_limits_match(self):
        for mode in ('3b', '7b'):
            _, plan = m.config(self.pack, mode)
            self.assertEqual(plan['limit'], {'diagnosis': [3072, 256, 300], 'repair': [3072, 512, 600]})
            self.assertEqual(plan['order'], list(m.ORDER63))
            self.assertEqual(plan['cap_nusd'], 0)
            self.assertEqual(plan['protocol'], m.sha(j.HERE.with_name('state63.py')))

    def test_altered_packet_rejected(self):
        for field in ('collector', 'protocol', 'limits', 'order', 'measurement', 'enrollment'):
            pack = deepcopy(self.packet)
            if field == 'measurement':
                pack['tasks']['tool-tank']['measurements']['P']['actual'][0] += 1
            elif field == 'enrollment':
                pack['tasks']['tool-tank']['accepted'][0] = '0' * 64
            elif field == 'limits':
                pack[field]['repair'][1] += 1
            elif field == 'order':
                pack[field].reverse()
            else:
                pack[field] = '0' * 64
            self.pack.write_bytes(m.encoded(pack))
            with self.assertRaises(ValueError):
                m.permit(self.pack, '3b', self.folder)

    def test_pinned_private_examples_required(self):
        with self.assertRaisesRegex(ValueError, 'changed test data'):
            j.preflight(self.packet, self.pack)

    def test_instrumentation_must_preserve_output(self):
        rows = [[[[1], 2], [0], [1]]]
        original = self.packet['tasks']['tool-tank']['source']
        replies = [[dict(status='PASS', actual=[0])], [dict(status='FAIL', actual=[2, 1])]]
        with patch.object(j.base, 'measure', side_effect=replies):
            with self.assertRaisesRegex(ValueError, 'inconsistent'):
                j.observe('tank', original, 'stock', rows)

    def test_sealed_replay_with_gate_and_continuation(self):
        seq = iter(['{"line":0}', json.dumps(cert('streak')), '{"source":"rejected"}',
                    '{}', '{}', '{}', '{}'])

        def fixture(mode, request, seconds):
            value = next(seq)
            if 'source' in value:
                self.assertEqual(seconds, 600)
                self.assertTrue((self.folder / 'tool-streak.gate').is_file())
            return dict(model=m.MODELS[mode], done=True, done_reason='stop',
                        message=dict(role='assistant', content=value), prompt_eval_count=100,
                        prompt_eval_cached_count=0, eval_count=12)
        args = self.pack, '3b', self.folder
        with patch.object(m, 'check_local'), patch.object(m, 'request', side_effect=fixture) as send, \
             redirect_stderr(StringIO()):
            receipt = m.collect(*args, m.permit(*args))
            replay, rows = m.verify(*args, receipt['closure'])
        self.assertEqual(receipt, replay)
        self.assertEqual(send.call_count, 7)
        self.assertEqual([k for k in rows if rows[k]['passed']], ['tool-streak'])
        self.assertEqual([k for k in rows if 'repair' in rows[k]], ['tool-streak'])
        self.assertFalse((self.folder / 'predict-tank.repair.start').exists())
        self.assertEqual(len(rows), 6)


if __name__ == '__main__':
    unittest.main()
