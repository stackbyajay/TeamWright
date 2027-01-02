"""Synthetic paired handoffs with immutable, byte-exact inputs."""
from copy import deepcopy
import hashlib
import json
import unittest

from aura import context_budget as budget
from aura import paired_delivery


class ContextBudget(unittest.TestCase):
    def setUp(self):
        self.brief = 'Report π in milliseconds.\n\nEarlier files\n{"fake":"🦉"}\r\n'
        self.draft = {'core': 'def build(x):\n    return {"path": x}\n',
                      'cli': 'import core\r\n# café and an escaped \\n\r\n'}
        self.tests = {'tests': 'import unittest\n# literal escapes \\u0041\n' +
                      'd = {"key": "\\\\", "value": [1,2,3]}\n' * 160}
        self.prior = dict(draft=self.draft, test=self.tests)

    def test_legacy_handoff_and_schema_roundtrip_every_stage(self):
        for arm in paired_delivery.ARMS:
            for stage in paired_delivery.STAGES:
                order = paired_delivery.STAGES
                prior = {k: self.prior[k] for k in order[:order.index(stage)]}
                with self.subTest(arm=arm, stage=stage):
                    row = budget.plan(self.brief, arm, stage, prior, limit=100000)
                    self.assertEqual((row['status'], row['format']), ('READY', 'inline'))
                    expected = paired_delivery.build(self.brief, arm, stage, prior)
                    self.assertEqual(budget.decode(row['payload']), expected)
                    self.assertEqual(row['upper'], row['bytes'] + 1024)
                    self.assertEqual(row['bytes'], len(row['payload'].encode('utf-8')))
                    self.assertGreater(row['bytes'], len(row['payload']))
                    self.assertEqual(json.loads(json.dumps(row)), row)

    def test_exact_boundaries_on_each_representation(self):
        def make(limit):
            return budget.plan(self.brief, 'solo', 'final', self.prior, limit=limit)

        normal = make(100000)
        self.assertEqual(make(normal['upper'])['format'], 'inline')
        compact = make(normal['upper'] - 1)
        self.assertEqual((compact['format'], compact['status']), ('files', 'READY'))
        self.assertEqual(compact['saved_bytes'], normal['bytes'] - compact['bytes'])
        self.assertGreater(compact['saved_bytes'], 1000)
        self.assertEqual(make(compact['upper'])['status'], 'READY')
        raw = compact['payload'].encode()
        self.assertEqual(compact['bytes'], len(raw))
        self.assertEqual(compact['sha256'], hashlib.sha256(raw).hexdigest())
        self.assertEqual(budget.decode(compact['payload']), budget.decode(normal['payload']))
        self.assertEqual(json.loads(raw)['files'], self.prior)
        held = make(compact['upper'] - 1)
        self.assertEqual(held['status'], 'HOLD_INPUT_SIZE')
        self.assertIsNone(held['payload'])
        self.assertEqual(held['sha256'], compact['sha256'])
        self.assertEqual((held['provider_calls'], held['charge_nusd']), (0, 0))
        self.assertEqual(budget.replay(held, self.brief, 'solo', 'final', self.prior,
                                       limit=held['limit']), held)
        with self.assertRaises(ValueError):
            budget.decode(held['payload'])

    def test_hidden_draft_does_not_affect_test_receipt_even_on_hold(self):
        for limit in (1, 1800, 100000):
            draft = {'core': 'HIDDEN' * 4000, 'cli': 'invisible'}
            def test_plan(data):
                return budget.plan(self.brief, 'team', 'test', {'draft': data}, limit=limit)
            self.assertEqual(test_plan(draft), test_plan(self.draft))
            self.assertNotIn('HIDDEN', json.dumps(test_plan(draft)))

    def test_arms_share_bounds_without_cross_arm_transfers(self):
        inputs = {'team': {'draft': self.draft}, 'solo': {'draft': {'cli': 'unique', 'core': 'x'*3000}}}
        rows = budget.pair(self.brief, 'test', inputs, limit=2000, overhead=500)
        self.assertEqual(rows['solo']['status'], 'HOLD_INPUT_SIZE')
        self.assertEqual(rows['team']['status'], 'READY')
        self.assertNotIn('unique', rows['team']['payload'])
        for row in rows.values():
            self.assertEqual((row['limit'], row['overhead']), (2000, 500))
        with self.assertRaises(ValueError):
            budget.pair(self.brief, 'test', {'team': inputs['team']}, limit=2000)

    def test_deterministic_compaction_and_no_mutation(self):
        before = deepcopy(self.prior)
        reverse = {'test': self.tests, 'draft': dict(reversed(self.draft.items()))}
        for limit in (1, 8000, 100000):
            def plan(prior):
                return budget.plan(self.brief, 'team', 'final', prior, limit=limit)
            self.assertEqual(plan(self.prior), plan(reverse))
            self.assertEqual(self.prior, before)

    def test_replay_refuses_forgery_and_untrusted_budget(self):
        row = budget.plan(self.brief, 'solo', 'final', self.prior, limit=30000, overhead=0)
        modified = row['payload'].replace('milliseconds', 'microseconds')
        for patch in (dict(sha256='0'*64), dict(overhead=False), dict(limit=30001),
                      dict(charge_nusd=0.0), dict(status='HOLD_INPUT_SIZE'),
                      dict(payload=modified, sha256=hashlib.sha256(modified.encode()).hexdigest())):
            with self.assertRaisesRegex(ValueError, 'match'):
                budget.replay(row | patch, self.brief, 'solo', 'final', self.prior,
                              limit=30000, overhead=0)
        with self.assertRaises(ValueError):
            budget.replay(row, self.brief, 'team', 'final', self.prior, limit=30000, overhead=0)

    def test_bad_inputs_cannot_be_sent(self):
        for limit, overhead in ((True, 1), (0, 0), (-1, 0), (3000, -1), (2000, False), (2000, 1.5)):
            with self.assertRaises(ValueError):
                budget.plan(self.brief, 'solo', 'draft', {}, limit=limit, overhead=overhead)
        for prior in ({}, {'draft': self.draft}, self.prior | {'answer': 'unrequested'}):
            with self.assertRaises(ValueError):
                budget.plan(self.brief, 'team', 'final', prior, limit=10000)
        with self.assertRaises(ValueError):
            budget.decode('{"prompt":"one","prompt":"two","schema":{}}')
        with self.assertRaises(ValueError):
            budget.decode('{"files":{"test":{}},"prompt":"","schema":{}}')
