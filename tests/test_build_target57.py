"""Regression of the reported failure class with local, reviewed source fixtures."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import dialogue, engineering, providers, repair
from aura.queue import Queue

PROJECT = Path(__file__).parent / 'fixtures' / 'summary'
FILE = 'build_target.py'
# This is a synthetic error. No output from the paid run is needed.
WHOLE_FLOAT = """def minimum(target):
    if type(target) not in (float, int) or target < 0 or int(target) != target:
        raise ValueError('invalid')
    return target
"""


class BuildTargetContract(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(providers, '_request', side_effect=AssertionError('offline only')))
        self.run_dir = Path(self.enterContext(TemporaryDirectory())) / 'run'
        dialogue.begin(self.run_dir, PROJECT)
        self.assertFalse((self.run_dir / 'outbox').exists())
        dialogue.respond(self.run_dir, 'yes', fixture=True)
        self.queue = Queue(self.run_dir / 'run.db')
        self.job = self.queue.snapshot()['plan']['jobs']['b']
        self.packet = dialogue.read(self.run_dir / 'outbox' / 'b-1.json')

    def test_public_float_witness_and_no_consumer_after_failure(self):
        packet = self.packet
        self.assertIn('minimum(3.0)', packet['brief'])
        self.assertEqual(packet['public_tests'], self.job['public'])
        self.assertNotIn('DerivedCount', json.dumps(packet))
        files = {FILE: WHOLE_FLOAT}
        handle = self.queue.submit('b', dict(ticket=packet['ticket'], files=files))
        review = self.queue.check('b', 'quality', handle)
        self.assertEqual(review['status'], 'FAIL')
        self.assertNotIn('private', review)
        self.assertEqual(review['public']['failed_ids'],
                         ['test_build_target.BuildCheck.test_reject_whole_float'])
        trace = repair.observe(self.job, dict(files=files, public=review['public']))
        self.assertEqual((trace['call'], trace['expected'], trace['observed']),
                         ('minimum(3.0)', 'ValueError', '3.0'))
        self.assertNotIn('DerivedCount', json.dumps(trace))
        self.assertEqual(self.queue.snapshot()['tasks']['c']['attempt'], 0)

    def test_type_is_checked_independently_from_equality(self):
        reference = (PROJECT / 'reference' / FILE).read_text()
        for expression in ('float(target)', 'False if target == 0 else target'):
            wrong = reference.replace('return target', 'return ' + expression)
            record = engineering.run_suite({FILE: wrong}, self.job['public'])
            self.assertIn('test_build_target.BuildCheck.test_zero_type', record['failed_ids'])
            self.assertEqual(len(record['failed_ids']), 2 if expression=='float(target)' else 1)
            trace = repair.observe(self.job,dict(files={FILE:wrong},public=record))
            self.assertEqual((trace['call'],trace['expected'],trace['observed']),
                             ('type(minimum(0)) is int','True','False'))

    def test_rejecting_zero_produces_a_direct_public_witness(self):
        wrong = (PROJECT / 'reference' / FILE).read_text().replace('target < 0', 'target <= 0')
        public = engineering.run_suite({FILE:wrong},self.job['public'])
        trace = repair.observe(self.job,dict(files={FILE:wrong},public=public))
        self.assertEqual((trace['call'],trace['expected'],trace['observed']),
                         ('minimum(0)','0','ValueError'))

    def test_type_witness_accepts_only_literal_direct_calls(self):
        for expr in ('type(minimum(x)), int', 'type(minimum(1)), float',
                     'type(minimum(1, arg=2)), int', 'helper(minimum(0)), int',
                     'type(minimum(0)), int, message', 'type(minimum(other())), int',
                     'type(minimum(set())), int', 'type(minimum([set()])), int'):
            body = ('from build_target import minimum\nclass T:\n def test_x(self):\n'
                    f'  self.assertIs({expr})\n')
            public = {'test_mod.py':body}
            with self.subTest(expr=expr),self.assertRaises(ValueError):
                repair._example(dict(files=self.job['files'],public=public),['test_mod.T.test_x'])

    def test_public_examples_do_not_replace_private_boundaries(self):
        # A program special-casing the published float still fails unseen values.
        trick = WHOLE_FLOAT.replace('target < 0', 'target == 3.0 and type(target) is float or target < 0')
        handle = self.queue.submit('b', dict(ticket=self.packet['ticket'], files={FILE:trick}))
        review = self.queue.check('b', 'quality', handle)
        self.assertEqual((review['public']['status'],review['private']['status'],review['status']),
                         ('PASS','FAIL','FAIL'))

    def test_first_draft_and_corrected_reference_remain_distinct(self):
        original = {FILE: WHOLE_FLOAT}
        corrected = {FILE: (PROJECT / 'reference' / FILE).read_text()}
        def observed(files):
            return dict(files=files, public=engineering.run_suite(files, self.job['public']))
        first, final = observed(original), observed(corrected)
        control = observed(self.job['files'])['public']
        change = repair.progress(first, final, control=control)
        self.assertEqual(change['outcome'], 'PUBLIC_PASS')
        self.assertEqual(change['fixed'], ['test_build_target.BuildCheck.test_reject_whole_float'])
        self.assertEqual(repair.choose(change,remaining=0), 'INDEPENDENT_REVIEW')
        self.assertEqual(first['public']['status'], 'FAIL')
        self.assertNotEqual(first['public']['source'],final['public']['source'])
        receipt = engineering.verify(self.job, 'fixture', dict(ticket='fixture',files=corrected),
                                     builder='fixture-builder', reviewer='independent')
        self.assertEqual(receipt['status'],'PASS')
