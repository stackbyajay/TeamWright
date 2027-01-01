"""Offline behavior comparison using the reviewed public row fixtures."""
from hashlib import sha256
from itertools import product
from pathlib import Path
import subprocess
import sys
import unittest

from aura import label84, row89
from tests.test_row87 import SAMPLE
from tests.test_row89 import FAILED
from tools import row_behavior as behavior

DROPPED = FAILED.replace('        else:\n            result.append(0)\n', '')


class Behavior(unittest.TestCase):
    def test_every_group_and_both_switches(self):
        probes = list(behavior._probes())
        groups = set()
        for i in range(0, 510 * 3, 3):
            direct, ink, pack = probes[i:i+3]
            self.assertEqual([p[2] for p in (direct, ink, pack)], [None, 0, 1])
            group = direct[3][1][1][0]
            groups.add(tuple(group))
            self.assertEqual(ink[3][1][1][0], [1 - v for v in group])
            self.assertEqual(pack[3][1][2], direct[3][1][2] ^ 255)
        self.assertEqual(groups, {g for n in range(1, 9) for g in product((0, 1), repeat=n)})

    def test_regression_despite_same_call_defect(self):
        result = behavior.compare(FAILED, DROPPED)
        old, new = result['baseline'], result['candidate']
        self.assertEqual(set(result), {'baseline', 'candidate', 'lost', 'restored',
                                       'repeat', 'complete', 'probes'})
        self.assertEqual(old['source'], row89.SOURCE)
        self.assertEqual(new['source'], '3b3f76582d99ba4e44a5699ba8c54d20cf3e64ac4248dda00c8bc459d52d4cda')
        self.assertEqual(old['defect'], new['defect'])
        self.assertNotEqual(old['behavior'], new['behavior'])
        self.assertEqual(old['missed_calls'], new['missed_calls'])
        self.assertGreater(old['missed_calls'], 0)
        self.assertEqual(old['wrong_direct'], 0)
        self.assertGreater(new['wrong_direct'], 0)
        self.assertEqual(result['lost'], new['wrong_outputs'] - old['wrong_outputs'])
        self.assertGreater(result['lost'], 0)
        self.assertEqual(result['restored'], 0)
        self.assertIs(result['repeat'], True)
        self.assertIs(result['complete'], False)

    def test_comment_changes_only_source(self):
        result = behavior.compare(FAILED, FAILED + '\n# same worker')
        old, new = result['baseline'], result['candidate']
        self.assertNotEqual(old['source'], new['source'])
        self.assertEqual(old['behavior'], new['behavior'])
        self.assertTrue(result['repeat'])
        self.assertEqual((result['lost'], result['restored']), (0, 0))

    def test_positive_and_complete_repeat(self):
        result = behavior.compare(DROPPED, SAMPLE)
        new = result['candidate']
        self.assertEqual(new['source'], sha256(SAMPLE.encode()).hexdigest())
        self.assertEqual(new['passed'], new['total'])
        self.assertEqual(new['probes_passed'], result['probes'])
        self.assertEqual(result['lost'], 0)
        self.assertGreater(result['restored'], 0)
        self.assertTrue(result['complete'])
        self.assertFalse(result['repeat'])
        self.assertFalse(behavior.compare(SAMPLE, SAMPLE)['repeat'])

    def test_equal_totals_can_hide_different_losses(self):
        def mutate(pixel):
            return SAMPLE.replace('    return', f'    if row == [{pixel}]: row.clear()\n    return')
        result = behavior.compare(mutate(127), mutate(128))
        self.assertEqual(result['baseline']['passed'], result['candidate']['passed'])
        self.assertEqual(result['candidate']['mutations'], 3)
        self.assertEqual((result['lost'], result['restored']), (3, 3))
        self.assertFalse(result['repeat'])

    def test_ordinary_bytes_and_calls_can_mask_unused_return(self):
        ignored = SAMPLE.replace('pack_byte(groups[i:i+8])',
                                 'pack_byte(groups[i:i+8]) * int(any(groups[i:i+8]))')
        result = behavior.compare(ignored, ignored + '\n')
        new = result['candidate']
        self.assertEqual((new['missed_calls'], new['failed_traces'], new['wrong_direct']), (0, 0, 0))
        self.assertGreater(new['wrong_outputs'], 0)
        self.assertTrue(result['repeat'])
        self.assertFalse(result['complete'])

    def test_order_matters_even_with_the_same_calls_and_bytes(self):
        reversed_calls = SAMPLE.replace('range(0, len(groups), 8)]', 'reversed(range(0, len(groups), 8))][::-1]')
        new = behavior.compare(SAMPLE, reversed_calls)['candidate']
        self.assertEqual(new['missed_calls'], 0)
        self.assertEqual(new['wrong_outputs'], 0)
        self.assertGreater(new['failed_traces'], 0)

    def test_exact_types_and_empty_row(self):
        wrong_types = [
            SAMPLE.replace('return [', 'return tuple([').rstrip() + ')',
            SAMPLE.replace('groups[i:i+8]', 'tuple(groups[i:i+8])'),
            SAMPLE.replace('ink_bits(row, cutoff)', 'ink_bits(row, float(cutoff))'),
            SAMPLE.replace(']) for', ']) or False for'),
            SAMPLE.replace('    groups =', '    if not row: return []\n    groups ='),
        ]
        for draft in wrong_types:
            with self.subTest(draft=draft):
                self.assertFalse(behavior.compare(SAMPLE, draft)['complete'])

    def test_child_protocol(self):
        def child(payload):
            return subprocess.run([sys.executable, '-IBS', str(Path(behavior.__file__).resolve())],
                                  text=True, input=payload, capture_output=True, timeout=10)
        payload = dict(previous=FAILED, proposed=DROPPED)
        response = child(label84.compact(payload))
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(response.stdout, label84.compact(behavior.compare(**payload)) + '\n')
        for invalid in (dict(payload, extra=True), dict(payload, previous=False), {}):
            response = child(label84.compact(invalid))
            self.assertNotEqual(response.returncode, 0)
            self.assertEqual(response.stdout, '')
