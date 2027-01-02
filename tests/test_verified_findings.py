"""Deterministic, trusted practice exercises. No external provider or production data."""
from dataclasses import FrozenInstanceError, replace
from unittest import TestCase
from unittest.mock import patch

from aura import verified_findings as vf


class Findings(TestCase):
    def setUp(self):
        self.job, self.changed = next(vf._jobs())
        self.review = vf.PracticeReview(sharing=True)

    def test_matched_jobs_measured_with_the_same_ceiling(self):
        with patch.object(vf.eng, 'run_suite', wraps=vf.eng.run_suite) as runner:
            result = vf.compare()
        before, after = result['no_sharing'], result['sharing']
        self.assertEqual(runner.call_count, before['launches'] + after['launches'])
        self.assertEqual(result['budget_per_job'], 4)
        self.assertEqual((before['launches'], after['launches'], after['reuses']), (12, 9, 3))
        self.assertEqual(before['jobs'], after['jobs'])
        self.assertEqual([r['regressions'] for r in after['jobs']], [0, 0, 1])
        self.assertEqual((result['model_calls'], result['approvals'], result['qualification']),
                         (0, 0, False))

    def test_only_the_same_context_can_consume_a_finding(self):
        j = self.job
        for key, value in [('mission', 'other'), ('requirement', 'new goal'),
                           ('verifier', 'observer'), ('builder', 'another'), ('timeout', 12),
                           ('inventory', tuple(reversed(j.inventory))),
                           ('files', self.changed.files),
                           ('files', {**j.files, 'extra.py': 'extra = 42'}),
                           ('files', {**j.files, 'order.py': j.files['order.py'] + '\n'}),
                           ('tests', {'test_order.py': j.tests['test_order.py'] + '\n'})]:
            with self.subTest(key=key):
                review = vf.PracticeReview(sharing=True)
                old = review.observe(j, 'triage')
                new = review.observe(replace(j, **{key: value}), 'implementation')
                self.assertNotEqual(old.context, new.context)
                self.assertEqual((review.launches, review.reuses), (2, 0))
                self.assertEqual(review.history[0], ('triage', old))

    def test_no_self_review_or_model_handoff(self):
        with patch.object(vf.eng, 'run_suite', side_effect=AssertionError):
            for name in ('builder', 'BUILDER', ' builder', ''):
                with self.assertRaises(ValueError):
                    self.review.observe(replace(self.job, verifier=name), 'triage')
            for role in ('qualification', 'model', 'owner', 'release'):
                with self.assertRaises(ValueError):
                    self.review.observe(self.job, role)
        self.assertEqual(self.review.history, ())

    def test_failed_execution_consumes_budget_and_invalidates_offer(self):
        first = self.review.observe(self.job, 'triage')
        with patch.object(vf.eng, 'run_suite', return_value={'status': 'TIMEOUT'}):
            with self.assertRaises(ValueError):
                self.review.observe(self.changed, 'implementation')
        self.assertEqual(self.review.history, (('triage', first),))
        self.review.observe(self.job, 'implementation')
        self.review.observe(self.job, 'audit')
        self.assertEqual((self.review.launches, self.review.reuses), (4, 0))
        with self.assertRaisesRegex(ValueError, 'budget exhausted'):
            self.review.observe(self.job, 'integration')

    def test_inconsistent_or_partial_results_never_become_observations(self):
        good = vf.eng.run_suite(self.job.files, self.job.tests)
        for field, value in [('source', 'wrong'), ('suite', 'wrong'), ('status', 'PASS'),
                             ('ran', True), ('ids', good['ids'][:1]), ('skipped', 1),
                             ('runner_exit', 1), ('failed_ids', ['unknown'])]:
            review = vf.PracticeReview(sharing=True)
            with patch.object(vf.eng, 'run_suite', return_value={**good, field: value}):
                with self.assertRaises(ValueError):
                    review.observe(self.job, 'triage')
            self.assertEqual(review.history, ())

    def test_no_changes_during_check_or_log_forwarding(self):
        real = vf.eng.run_suite
        def mutate(*args, **kwargs):
            self.job.files['order.py'] += '\n'
            return real(*args, **kwargs)
        with patch.object(vf.eng, 'run_suite', side_effect=mutate):
            with self.assertRaisesRegex(ValueError, 'context changed'):
                self.review.observe(self.job, 'triage')
        self.assertFalse(self.review.history)
        finding = self.review.observe(self.job, 'triage')
        self.assertFalse({'log', 'files', 'tests', 'approval'} & vars(finding).keys())
        with self.assertRaises(FrozenInstanceError):
            finding.failed = ()
        with patch.object(vf.eng, 'run_suite', side_effect=AssertionError):
            self.assertEqual(self.review.observe(self.job, 'implementation'), finding)
        self.assertEqual(self.review.history, (('triage', finding), ('implementation-reuse', finding)))

    def test_fresh_integration_and_audit_never_use_cached_findings(self):
        for role in ('integration', 'audit'):
            self.review.observe(self.job, 'triage')
            self.review.observe(self.job, role)
        self.assertEqual((self.review.launches, self.review.reuses), (4, 0))
