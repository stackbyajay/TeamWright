"""Tests for paired diagnosis and repair. No provider traffic."""
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import judge62 as j

m = j.m
ANSWERS = {'energy': (6, 'B', 'R'), 'pulses': (9, 'D', 'P'), 'slew': (8, 'A', 'Q')}


def answer(name):
    return json.dumps(dict(zip(('line', 'cause', 'check'), ANSWERS[name])))


class TraceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.packet = j.public_pack()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pack = Path(temp.name) / 'public.json'
        self.pack.write_bytes(m.encoded(self.packet))
        self.tasks = self.packet['tasks']

    def test_measured_traces(self):
        for name, expected in [('energy', (2, 14, 5)), ('pulses', (4, 0, 1)), ('slew', (3, 6, 7))]:
            trace = self.tasks['trace-' + name]['trace']
            t = trace['tick']
            self.assertEqual(trace['actual'][:t], trace['expected'][:t])
            self.assertEqual((t, trace['actual'][t], trace['expected'][t]), expected)

    def test_pairs_differ_only_in_evidence(self):
        for name in ANSWERS:
            plain = self.tasks['plain-' + name]
            trace = self.tasks['trace-' + name]
            self.assertNotIn('trace', plain)
            self.assertEqual(plain, {k: v for k, v in trace.items() if k != 'trace'})
            a, b = (m.prompt(task, 'diagnosis') for task in (plain, trace))
            self.assertNotIn('Actual output', a)
            start = b.index('Execution evidence')
            end = b.index('Exactly one statement', start)
            self.assertEqual(b[:start] + b[end:], a)
            self.assertIn('First mismatch', b[start:end])
            self.assertNotIn(trace['accepted'][0], b)
            self.assertNotIn(answer(name), b)

    def test_repair_requests_are_identical(self):
        for name in ANSWERS:
            a, b = (m.prompt(self.tasks[arm + '-' + name], 'repair', answer(name))
                    for arm in ('plain', 'trace'))
            self.assertEqual(a, b)
            self.assertNotIn('Actual output', a)
            self.assertNotIn('Required output', a)

    def test_only_one_certificate_passes(self):
        for key, task in self.tasks.items():
            passed = []
            for n, reason, check in product(range(1, 11), 'ABCD', 'PQR'):
                if m.gate(task, json.dumps(dict(line=n, cause=reason, check=check))):
                    passed.append((n, reason, check))
            self.assertEqual(passed, [ANSWERS[key.split('-')[1]]])

    def test_strict_types_and_single_answer(self):
        task = self.tasks['plain-energy']
        for response in ['{"line":3,"line":6,"cause":"B","check":"R"}',
                         '{"line":6,"cause":"B","check":"R","extra":1}',
                         '{"line":6.0,"cause":"B","check":"R"}',
                         '{"line":true,"cause":"B","check":"R"}', '[]', 'null',
                         answer('slew'), answer('energy') + ' done']:
            self.assertFalse(m.gate(task, response))
            with self.assertRaises(ValueError):
                m.prompt(task, 'repair', response)

    def test_untrusted_trace_and_unknown_metadata_rejected(self):
        for change in ('trace', 'extra', 'order', 'limit', 'reply'):
            changed = deepcopy(self.packet)
            if change == 'trace':
                changed['tasks']['trace-pulses']['trace']['tick'] = 2
            elif change == 'extra':
                changed['comment'] = 'extra'
            elif change == 'order':
                changed['order'].reverse()
            elif change == 'limit':
                changed['limits']['repair'][1] += 1
            else:
                changed['tasks']['plain-slew']['accepted'] = []
            self.pack.write_bytes(m.encoded(changed))
            with self.assertRaises(ValueError):
                m.config(self.pack, '3b')

    def test_alternative_encoding_cannot_reissue_job(self):
        self.pack.write_bytes(self.pack.read_bytes() + b'\n')
        with self.assertRaises(ValueError):
            m.config(self.pack, 'gemini')

    def test_changed_oracle_rejected(self):
        with self.assertRaisesRegex(ValueError, 'changed test data'):
            j.preflight(self.packet, self.pack)

    def test_equal_stage_limits_and_total_cost(self):
        for mode in m.MODELS:
            _, plan = m.config(self.pack, mode)
            self.assertEqual(plan['limit'], {'diagnosis': [3072, 256, 300], 'repair': [3072, 512, 600]})
            self.assertEqual(plan['order'], list(m.ORDER62))
            expected = 25_000_000 if mode == 'gemini' else 0
            self.assertEqual(plan['cap_nusd'], expected)
        wanted = 6 * sum(a * 300 + b * 2500 for a, b, _ in m.LIMITS.values())
        self.assertEqual(wanted, 22_579_200)
        self.assertLess(wanted, m.CAP62)

    def test_all_prompts_fit_with_maximum_generation(self):
        for key, task in self.tasks.items():
            for stage, (budget, out, _) in m.LIMITS.items():
                text = m.prompt(task, stage, answer(key.split('-')[1]))
                bound = len(text.encode()) + 128
                self.assertLessEqual(bound, budget)
                self.assertLessEqual(bound + out, 4096)

    def test_paid_destination_bound_to_collector(self):
        with self.assertRaisesRegex(ValueError, 'destination'):
            m.permit(self.pack, 'gemini', self.pack.parent / 'records-062')

    def test_rejected_diagnosis_never_requests_repair(self):
        def respond(mode, data, seconds):
            self.assertEqual(seconds, 300)
            return dict(model=m.MODELS[mode], done=True, done_reason='stop',
                        message=dict(role='assistant', content='{}'), prompt_eval_count=19, prompt_eval_cached_count=0, eval_count=2)
        root = self.pack.parent / 'test'
        args = self.pack, '3b', root
        with patch.object(m, 'check_local'), patch.object(m, 'request', side_effect=respond) as dispatch:
            result = m.collect(*args, m.permit(*args))
            receipt, replies = m.verify(*args, result['closure'])
        self.assertEqual(result, receipt)
        self.assertEqual(dispatch.call_count, 6)
        self.assertFalse(list(root.glob('*.repair.start')))
        self.assertTrue(all(not r['passed'] for r in replies.values()))

    def test_only_permitted_repair_attempts_count(self):
        responses = {}
        for key, action in zip(m.ORDER62, ('DISCARD', 'SKIP_STAGE', 'SKIP_PROVIDER',
                                           'CONTINUE', None, None), strict=True):
            responses[key] = dict(passed=True, diagnosis=answer(key.split('-')[1]),
                                  repair='', repair_meter={'action': action})
        case = {'diagnosed': True, 'status': 'INVALID_REPLY', 'selected_delta': {'before': 8, 'after': 8}}
        rows = {k: [] for k in j.FIX}
        with patch.object(m, 'verify', return_value=({}, responses)), \
                patch.object(j, 'public_pack', return_value=self.packet), \
                patch.object(j, 'preflight', return_value=(rows, rows)), \
                patch.object(j.base, 'assess', side_effect=lambda *a: deepcopy(case)):
            grade = j.grade(self.pack, '3b', None, None, None)
        self.assertEqual([grade['projects'][k]['attempted'] for k in m.ORDER62],
                         [True, False, False, True, True, True])
        self.assertEqual(grade['arms']['plain']['attempts'], 2)
        self.assertEqual(grade['arms']['trace']['attempts'], 2)


if __name__ == '__main__':
    unittest.main()
