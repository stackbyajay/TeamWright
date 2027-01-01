"""Bounded run incidents. Every provider and clock is replaced by a fixture."""
import contextlib
import io
import json
import os
import unittest
from unittest.mock import patch

from tests import test_match61 as base
from tools import judge61 as judge

m = base.match


class LimitTests(unittest.TestCase):
    def setUp(self):
        self.fx = base.MatchTests()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.stderr = io.StringIO()
        redirection = contextlib.redirect_stderr(self.stderr)
        redirection.__enter__()
        self.addCleanup(redirection.__exit__, None, None, None)

    def execute(self, change, mode='3b'):
        if mode == 'gemini':
            self.fx.confirm_mock()

        def edited(*args):
            result = self.fx.respond(*args)
            change(self.fx.request.call_count, result)
            return result

        self.fx.request.side_effect = edited
        result = self.fx.collect(mode)
        root = self.fx.base / mode
        count = self.fx.request.call_count
        os.environ.clear()
        check, rows = m.verify(self.fx.pack, mode, root, result['closure'])
        self.assertEqual(self.fx.request.call_count, count)
        self.assertEqual(result, check)
        self.assertEqual(result['events'], [json.loads(x) for x in self.stderr.getvalue().splitlines()])
        self.assertEqual(result['totals']['calls'], count)
        self.assertEqual(result['call_budget']['reached'], count == 6)
        return result, rows

    def test_full_answer_at_limit_can_advance(self):
        def change(i, raw):
            if i == 1:
                raw['eval_count'] = 256
        result, rows = self.execute(change)
        event, = result['events']
        self.assertEqual(event['action'], 'CONTINUE')
        self.assertEqual(event['reasons'][0]['reason'], 'REACHED')
        self.assertEqual(event['reasons'][0]['excess'], 0)
        self.assertIn('repair', rows['fifo'])
        self.assertEqual(result['totals']['calls'], 6)

    def test_hard_excess_counted_and_discarded_even_with_correct_json(self):
        def change(i, raw):
            if i == 1:
                raw.update(eval_count=261, load_duration=300, prompt_eval_duration=1100,
                           eval_duration=1200)
        result, rows = self.execute(change, '7b')
        event, = result['events']
        self.assertEqual(event['reasons'][0]['excess'], 5)
        self.assertEqual(event['meter']['breakdown']['generation_ns'], 1200)
        self.assertEqual(result['totals']['output'], 261 + 4 * 41)
        self.assertFalse(rows['fifo']['passed'])
        self.assertNotIn('repair', rows['fifo'])
        self.assertTrue(rows['meter']['repair'])

    def test_estimate_is_distinct_from_hard_input_limit(self):
        def change(i, raw):
            if i == 1:
                raw['prompt_eval_count'] = 3000
            elif i == 3:
                raw['prompt_eval_count'] = 3080
        result, rows = self.execute(change)
        first, second = result['events']
        self.assertEqual(first['action'], 'CONTINUE')
        self.assertEqual(first['reasons'][0]['reason'], 'INPUT_ABOVE_ESTIMATE')
        self.assertEqual(second['action'], 'DISCARD')
        self.assertEqual(second['reasons'][-1]['excess'], 8)
        self.assertTrue(rows['fifo']['passed'] and rows['meter']['passed'])
        self.assertFalse(rows['relay']['passed'])

    def test_cutoff_at_limit_is_never_accepted_as_complete(self):
        def change(i, raw):
            if i == 2:
                raw.update(done_reason='length', eval_count=512)
        result, rows = self.execute(change)
        self.assertEqual(result['events'][0]['reasons'][0]['reason'], 'PROVIDER_CUTOFF')
        self.assertEqual(rows['fifo']['repair'], '')
        self.assertTrue(rows['relay']['repair'])
        before = {f'public/{i}': 'FAIL' for i in range(24)}
        with patch.object(judge, 'score', return_value=before) as score:
            decision = judge.assess('fifo', 'old', rows['fifo'], None, None)
            self.assertEqual(score.call_count, 1)
            self.assertEqual(decision['status'], 'LIMIT_BLOCKED')
            self.assertEqual(decision['baseline'], decision['selected'])

    def test_oversized_preflight_does_not_reserve_or_spend(self):
        obj = json.loads(self.fx.pack.read_bytes())
        obj['tasks']['fifo']['spec'] += 'x' * 4096
        self.fx.pack.write_bytes(base.encode(obj))
        result, rows = self.execute(lambda *_: None)
        event, = result['events']
        self.assertEqual(event['action'], 'SKIP_STAGE')
        self.assertEqual(result['totals']['calls'], 4)
        self.assertIsNone(event['meter'])
        self.assertFalse((self.fx.base/'3b/fifo.diagnosis.start').exists())
        self.assertIn('repair', rows['meter'])

    def test_measured_late_reply_consumes_attempt(self):
        def change(i, raw):
            if i == 1:
                m.time.ns += 301_000_000_000
        result, rows = self.execute(change)
        event, = result['events']
        self.assertGreater(event['reasons'][0]['excess'], 1_000_000_000)
        self.assertFalse(rows['fifo']['passed'])
        self.assertTrue(rows['relay']['passed'])
        self.assertEqual(result['totals']['unmetered'], 0)

    @staticmethod
    def timeout_first(i, raw):
        if i == 1:
            raise TimeoutError('sensitive transport message')

    def test_local_timeout_never_retries_and_sibling_continues(self):
        result, rows = self.execute(self.timeout_first)
        self.assertEqual(result['totals']['calls'], 5)
        self.assertEqual(result['totals']['unmetered'], 1)
        self.assertEqual(rows['fifo']['diagnosis_meter']['action'], 'DISCARD')
        self.assertTrue(rows['meter']['passed'])
        self.assertNotIn('sensitive', self.stderr.getvalue())

    def test_uncertain_remote_usage_holds_all_other_paid_work(self):
        result, rows = self.execute(self.timeout_first, 'gemini')
        self.assertEqual(result['totals']['calls'], 1)
        self.assertFalse(result['cost_known'])
        self.assertEqual(result['totals']['unmetered'], 1)
        self.assertEqual(rows['meter']['diagnosis_meter']['action'], 'SKIP_PROVIDER')
        self.assertNotIn('sensitive', self.stderr.getvalue())

    def test_429_never_guesses_quota_or_retries(self):
        def change(i, raw):
            if i == 2:
                raise m.RateLimited()
        result, rows = self.execute(change, 'gemini')
        self.assertEqual(result['totals']['calls'], 2)
        self.assertEqual(result['totals']['nusd'], 125600)
        self.assertFalse(result['cost_known'])
        self.assertEqual(len(rows), 3)
        self.assertFalse((self.fx.base/'gemini/relay.diagnosis.start').exists())

    def test_thought_tokens_are_counted_once(self):
        def change(i, raw):
            if i == 1:
                raw['usageMetadata'].update(thoughtsTokenCount=220, totalTokenCount=337)
        result, rows = self.execute(change, 'gemini')
        flag, = result['events']
        why = flag['meter']['breakdown']
        self.assertEqual(why['visible_tokens'], 40)
        self.assertEqual(why['thought_nusd'], 220*2500)
        self.assertEqual(result['totals']['output'], 260+4*41)
        self.assertNotIn('repair', rows['fifo'])

    def test_new_policy_requires_new_release(self):
        self.fx.confirm_mock()
        args = self.fx.pack, 'gemini', self.fx.base/'attempt'
        with self.assertRaisesRegex(ValueError, 'Muse'):
            m.collect(*args, m.permit(*args))
        self.fx.request.assert_not_called()

    def test_relabelled_legacy_job_cannot_run(self):
        obj = json.loads(self.fx.pack.read_bytes())
        obj.update(job=m.JOB)
        self.fx.pack.write_bytes(base.encode(obj))
        with self.assertRaisesRegex(ValueError, 'wrong public pack'):
            self.fx.collect('gemini')
        self.fx.request.assert_not_called()

    def test_altered_warning_rejected_even_with_new_inventory_digest(self):
        self.fx.cut.add('relay')
        self.execute(lambda *_: None)
        root = self.fx.base/'3b'
        incident = root/'relay.diagnosis.limits.json'
        event = json.loads(incident.read_bytes())
        event.update(action='CONTINUE')
        incident.write_bytes(base.encode(event))
        summary = root/'closed.json'
        closed = json.loads(summary.read_bytes())
        closed['events'] = [event]
        closed['entries'][incident.name] = m.sha(incident)
        summary.write_bytes(base.encode(closed))
        with self.assertRaisesRegex(ValueError, 'mismatched record'):
            m.verify(self.fx.pack, '3b', root, m.sha(summary))

    def test_malformed_counter_still_requires_reconciliation(self):
        def change(i, raw):
            raw['eval_count'] = True
        with self.assertRaisesRegex(ValueError, 'counter'):
            self.execute(change)
        stopped = json.loads((self.fx.base/'3b/STOP.json').read_bytes())
        self.assertEqual(stopped['reservations'], ['fifo.diagnosis.start'])
        self.assertEqual(self.fx.request.call_count, 1)
        self.assertFalse((self.fx.base/'3b/closed.json').exists())
