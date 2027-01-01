"""Failure-path tests for the pre-release, offline-only review workflow."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest
from unittest.mock import patch

from aura import row810, row89
from aura.dialogue import read
from aura.engineering import digest
from tests.test_row87 import SAMPLE
from tests.test_row89 import FAILED
from tests.test_row810 import REVIEW, WEAK, fixture
from tests.test_row_behavior import DROPPED
from tools.row_behavior import compare
from tools.row_campaign import Campaign, experiment, initialize_controls, screen
from tools.trial810 import ReviewTrial


class Safeguards(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name)
        self.store = self.base/'shared'
        initialize_controls(self.store)
        self.record = dict(source=FAILED,required=[[0,1],[0,0]],observed=[[0,1]],output=[64,0])
        for target, value in [('tools.trial87.evidence', {}), ('tools.trial89.rejection', self.record),
                              ('tools.trial810.verify_previous', None)]:
            context = patch(target, return_value=value)
            context.start()
            self.addCleanup(context.stop)
        context = patch('aura.providers._request', side_effect=AssertionError('unexpected network'))
        blocked = context.start()
        self.addCleanup(context.stop)
        self.addCleanup(blocked.assert_not_called)

    def job(self, name, worker=fixture):
        return ReviewTrial(self.base/name, self.base, 'row', fixture=worker, campaign=self.store)

    def test_missing_store_is_not_a_fresh_attempt(self):
        with self.assertRaises(ValueError):
            ReviewTrial(self.base/'job',self.base,'row',fixture=fixture)
        with self.assertRaises(FileNotFoundError):
            Campaign(self.base/'missing',self.base/'job').start(experiment())
        with self.assertRaises(FileExistsError):
            initialize_controls(self.store)

    def test_changed_history(self):
        (self.store/'history.json').write_text('{}')
        report=self.job('run').run()
        self.assertEqual(report['status'],'BLOCKED')
        self.assertEqual(report['rows'],[])

    def test_empty_or_rephrased_plan(self):
        for item in [{},dict(experiment(),hypothesis='Try again'),dict(experiment(),observations={})]:
            with self.assertRaises(ValueError):
                Campaign(self.store,self.base/'run').start(item)
        self.assertFalse(list(self.store.glob('*/reserved.json')))

    def test_launch_race(self):
        def reserve(i):
            try:
                Campaign(self.store,self.base/str(i)).start(experiment())
                return True
            except ValueError:
                return False
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(reserve,range(16))),1)

    def test_interrupted_plan_consumed(self):
        Campaign(self.store,self.base/'old').start(experiment())
        outcome=self.job('renamed').run()
        self.assertEqual(outcome['rows'],[])
        self.assertIn('already attempted',str(outcome['reason']))

    def test_no_cross_version_retry_after_weak_review(self):
        first=self.job('old',lambda *_:WEAK).run()
        self.assertEqual([r['decision'] for r in first['rows']],['REVIEW_REJECT'])
        self.assertFalse((self.base/'old/calls/code').exists())
        self.assertEqual(self.job('next').run()['rows'],[])
        outcome=read(next(self.store.glob('*/outcome.json')))
        self.assertEqual(outcome['result'],digest(first))
        self.assertEqual(outcome['next_action'],'ESCALATE')
        self.assertFalse(outcome['qualified'])

    def test_reject_changed_proof_before_developer(self):
        job=self.job('tamper')
        original=job.phase
        def alter(slot,plan=None):
            if slot=='code':
                path=job.root/'diagnosis.json'
                path.write_text(json.dumps(dict(read(path),cause_verified=1)))
            return original(slot,plan)
        with patch.object(job,'phase',side_effect=alter):
            report=job.run()
        self.assertEqual(len(report['rows']),1)
        self.assertEqual(report['status'],'BLOCKED')
        self.assertFalse((job.root/'calls/code').exists())

    def test_each_required_diagnostic_value(self):
        for key in REVIEW:
            bad=deepcopy(REVIEW)
            if isinstance(bad[key],list):
                for i in range(len(bad[key])):
                    wrong=deepcopy(bad)
                    wrong[key][i]^=1
                    with self.assertRaises(ValueError): row810.request('code',self.record,wrong)
            else:
                bad[key]=not bad[key] if key=='skip_when' else bad[key]+1
                with self.assertRaises(ValueError): row810.request('code',self.record,bad)
        for item in [dict(REVIEW,skip_when=0), dict(REVIEW,calls=[False]+REVIEW['calls'][1:]),
                     dict(REVIEW,condition_line=7.0),dict(REVIEW,changed_bytes=REVIEW['changed_bytes'][:-1])]:
            with self.assertRaises(ValueError): row810.validate(self.record,item)

    def test_regression_is_measured_even_with_different_source(self):
        other=DROPPED.replace('result','other_name')
        result=screen(FAILED,other)
        self.assertEqual(result['outcome'],'REGRESSION')
        self.assertTrue(result['repeat'])
        self.assertGreater(result['lost'],0)
        self.assertEqual(result['action'],'ESCALATE')

    def test_no_weaker_comparison(self):
        with self.assertRaises(ValueError):
            screen(DROPPED,FAILED)

    def test_false_complete_receipt(self):
        result=compare(FAILED,SAMPLE)
        for key in ['wrong_outputs','missed_calls','mutations','failed_traces','probes_passed']:
            bad=deepcopy(result)
            bad['candidate'][key]=1
            with patch('tools.row_campaign.subprocess.run') as call:
                call.return_value.returncode=0
                call.return_value.stderr=b''
                call.return_value.stdout=json.dumps(bad).encode()
                with self.assertRaises(ValueError):
                    screen(FAILED,SAMPLE)

    def test_behavior_witness_changed_before_acceptance(self):
        job=self.job('tamper')
        inspect=job.inspect
        def alter(slot,answer):
            proof=inspect(slot,answer)
            if slot=='code':
                (job.root/'behavior.json').write_text('{}')
            return proof
        with patch.object(job,'inspect',side_effect=alter), patch.object(job,'verify_join') as join:
            report=job.run()
            join.assert_not_called()
        self.assertIn('behavior evidence changed',str(report['reason']))
        self.assertFalse((job.root/'product').exists())

    def test_no_report_or_product_on_close_failure(self):
        job=self.job('failed-close',lambda *_: WEAK)
        with patch.object(job.campaign,'finish',side_effect=OSError('write failed')):
            with self.assertRaises(OSError): job.run()
        self.assertFalse((job.root/'result.json').exists())
        self.assertFalse((job.root/'product').exists())
        self.assertEqual(self.job('restart').run()['rows'],[])
