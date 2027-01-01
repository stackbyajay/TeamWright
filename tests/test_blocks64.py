"""Offline controls for the archived multi-component recovery."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import judge64 as j, usage64, workflow64 as w

m = j.m
DRAFT = dict(
    peak_pos='def peak_pos(block): return block.index(max(block, key=abs)) if block else None',
    chunks='def chunks(samples, width): return [samples[i:i+width] for i in range(0, len(samples), width)]',
    block_peaks='def block_peaks(samples, width): return [peak_pos(chunk) for chunk in chunks(samples, width)]')
GOOD = 'def block_peaks(samples, width): return [i * width + peak_pos(chunk) for i, chunk in enumerate(chunks(samples, width))]'
GOLD = dict(cause='C', block=1, local=0, expected=2, probe=3)


def links():
    helpers = {k: DRAFT[k] for k in ('peak_pos', 'chunks')}
    return {key: dict(id=m.digest(key), packet=m.digest([key]), sources=helpers.copy()) for key in j.NAMES}


class Blocks(unittest.TestCase):
    def setUp(self):
        self.obj, self.cert = j.build(DRAFT, links())
        self.a, self.b = (self.obj['tasks'][key] for key in m.ORDER64)

    def test_observe_failure_without_changing_input(self):
        self.assertEqual(self.cert, GOLD)
        self.assertEqual(self.a['actual'], [1, 0])
        self.assertEqual(self.b['trace'][1], dict(start=2, values=[4, -1], local=0, stored=0, block=1))
        self.assertEqual(m.digest(self.obj['tasks']), m.TASKS64)

    def test_reject_modified_archive_before_execution(self):
        with self.assertRaises(ValueError):
            j.measure(dict(DRAFT, block_peaks=GOOD), [[], 1])

    def test_reject_stale_source(self):
        changed = links()
        changed[j.NAMES[1]]['sources']['chunks'] += ' '
        with self.assertRaises(ValueError):
            j.build(DRAFT, changed)

    def test_reject_reused_handoff(self):
        changed = links()
        changed[j.NAMES[1]] = changed[j.NAMES[0]]
        with self.assertRaises(ValueError):
            j.build(DRAFT, changed)

    def test_prompts_isolate_trace(self):
        self.assertEqual(self.a, {k: v for k, v in self.b.items() if k != 'trace'})
        self.assertNotIn('Measured helper', m.prompt(self.a, 'diagnosis'))
        self.assertIn('Measured helper', m.prompt(self.b, 'diagnosis'))
        self.assertEqual(m.prompt(self.a, 'repair', json.dumps(GOLD)),
                         m.prompt(self.b, 'repair', json.dumps(GOLD)))

    def test_wrong_probe_never_unlocks_repair(self):
        for task in (self.a, self.b):
            with self.assertRaises(ValueError):
                m.prompt(task, 'repair', json.dumps(dict(GOLD, probe=1)))

    def test_bad_types_do_not_get_credit(self):
        for bad in [dict(GOLD, block=True), dict(GOLD, probe=3.0), dict(GOLD, cause='c'),
                    dict(GOLD, local=False), dict(GOLD, answer='extra'), [], None]:
            self.assertFalse(m.gate(self.b, json.dumps(bad)))
            self.assertFalse(j.classify(bad, GOLD, {'local': 1})['diagnosed'])
        self.assertFalse(m.gate(self.a, '{"block":1,' + json.dumps(GOLD)[1:]))

    def test_transfer_index_flag(self):
        result = j.classify(dict(GOLD, probe=1), GOLD, {'local': 1})
        self.assertEqual(result['issues'], ['SECOND_INPUT_LOCAL_INDEX'])
        self.assertEqual(len(result['correct']), 4)

    def test_unapproved_routes(self):
        with TemporaryDirectory() as tmp, patch.object(m, 'request') as mock:
            path = Path(tmp)/'pack'
            m.write(path, self.obj)
            for mode in ('gemini', '3b'):
                with self.assertRaisesRegex(ValueError, 'only the approved'):
                    m.config(path, mode)
            mock.assert_not_called()

    def test_unbound_links_rejected(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/'pack'
            m.write(path, self.obj)
            with self.assertRaisesRegex(ValueError, 'unrecognized'):
                m.config(path, '7b')

    def test_empty_short_and_ties(self):
        self.assertEqual(j.expected([], 2), [])
        self.assertEqual(j.expected([1, -1, 0, -7, 2], 2), [0, 3, 4])
        self.assertEqual(j.expected([-8, 1], 9), [0])

    def test_reference_checked_separately(self):
        self.assertEqual(j.sha_text(GOOD), j.REFERENCE_SHA)
        self.assertEqual(usage64.check(dict(DRAFT, block_peaks=GOOD))['status'], 'PASS')
        self.assertEqual(usage64.check(DRAFT)['reason'], 'WRONG_RESULT')

    def test_reject_second_split(self):
        code = GOOD.replace('return [', 'unused = chunks(samples, width); return [')
        self.assertEqual(usage64.check(dict(DRAFT, block_peaks=code))['reason'], 'SPLIT_COUNT')

    def test_reject_missing_later_peaks(self):
        code = GOOD.replace('peak_pos(chunk)', '(peak_pos(chunk) if i == 0 else chunk.index(max(chunk,key=abs)))')
        self.assertEqual(usage64.check(dict(DRAFT, block_peaks=code))['reason'], 'PEAK_COVERAGE')

    def test_reject_ignored_later_results(self):
        code = GOOD.replace('peak_pos(chunk)', '(peak_pos(chunk) if i == 0 else 0*peak_pos(chunk)+chunk.index(max(chunk,key=abs)))')
        self.assertEqual(usage64.check(dict(DRAFT, block_peaks=code))['reason'], 'PEAK_NOT_USED')

    def test_missing_child_fails_closed(self):
        with patch.object(usage64.subprocess, 'run', side_effect=OSError):
            self.assertEqual(usage64.check(dict(DRAFT, block_peaks=GOOD))['status'], 'ERROR')

    def test_unapproved_source_not_submitted(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            m.write(root/'original.json', DRAFT)
            with self.assertRaises(ValueError):
                w.finish(root, GOOD)
            self.assertFalse((root/'consumer.json').exists())

    def test_duplicate_split_blocked_before_admission(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            m.write(root/'original.json', DRAFT)
            code = GOOD.replace('return [', 'unused = chunks(samples, width); return [')
            with self.assertRaisesRegex(ValueError, 'SPLIT_COUNT'):
                w.finish(root, code, approved_sha256=j.sha_text(code))
            self.assertFalse((root/'consumer.json').exists())
