"""Offline regressions for the two-attempt protocol using the trusted framing control."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from aura.dialogue import read, timestamp
from aura.manager import dump
from tests import test_verified_repair as helpers
from tools import verified_repair as trial


class ControlIdentity(unittest.TestCase):
    def test_matching_cases_from_wrong_task_are_not_a_control(self):
        def wrong_task(path):
            data = read(path)
            if path == trial.QA/'framing-starter.json':
                data['task'] = 'pcm'
            return data

        with patch.object(trial, 'read', side_effect=wrong_task):
            with self.assertRaises(ValueError):
                trial.controls('framing')


class AttemptHistory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Reuse the simulated transport without running the historical PCM submission.
        cls.enterClassContext(patch.dict(trial.TASKS, {'framing': 'framing'}, clear=True))

        class FramingFixture(helpers.Trial):
            pass

        cls.fixture = FramingFixture
        cls.fixture.setUpClass()

    def setUp(self):
        self.case = self.fixture()
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()

    def reviewed_reference(self):
        self.case.authorize()
        subject = self.case.step('write')['subject']
        self.case.review('source', subject, safe_to_run=True, linear=True, correct=True)
        report = read(trial.QA/'framing-reference.json')
        self.assertEqual(subject, report['source_sha256'])
        report['utc'] = timestamp()
        # Reuse the already measured reference rows, separate from the report under test.
        self.rows = deepcopy(self.case.scope['tasks']['framing']['controls']['reference'])
        summary = dict(cases=trial.cases(self.rows), counts=deepcopy(report['counts']))
        self.scorer = self.enterContext(patch.object(trial, 'score', return_value=(summary, self.rows)))
        return report

    def test_blocked_integration_cannot_qualify_on_passing_case_counts(self):
        dump(self.case.one/'independent.json', self.reviewed_reference())
        self.rows['integrated'].update(status='BLOCKED', baseline_ids=None,
                                       baseline_subtests=None, reason='test inventory changed')
        with self.assertRaises(ValueError):
            self.case.step('finish', trusted=True)
        self.scorer.assert_called_once()
        self.assertFalse((self.case.one/'decision.json').exists())

    def test_fabricated_regression_even_when_all_cases_match(self):
        report = self.reviewed_reference()
        report['regressions']['integrated'] = [next(iter(report['cases']['integrated']))]
        dump(self.case.one/'independent.json', report)
        with self.assertRaises(ValueError):
            self.case.step('finish', trusted=True)
        self.assertFalse((self.case.one/'decision.json').exists())

    def test_omitted_restoration_even_when_all_cases_match(self):
        report = self.reviewed_reference()
        report['restored']['frames/public'].pop()
        dump(self.case.one/'independent.json', report)
        with self.assertRaises(ValueError):
            self.case.step('finish', trusted=True)
        self.assertFalse((self.case.one/'decision.json').exists())

    def test_changed_review_cannot_reopen_a_closed_attempt(self):
        self.case.authorize(False)
        self.assertEqual(self.case.step('finish')['next'], 'RETRY')
        self.case.step('diagnose', 2)
        path = self.case.one/'cause.review.json'
        path.write_text(json.dumps(dict(read(path), cause_verified=True, at=timestamp())))
        with self.assertRaises(ValueError):
            self.case.step('write')
        self.assertEqual(self.case.calls.call_count, 2)
        self.assertFalse((self.case.one/'write.reserved').exists())

    def test_extra_reservation_after_success_invalidates_history(self):
        dump(self.case.one/'independent.json', self.reviewed_reference())
        decision = self.case.step('finish', trusted=True)
        self.assertEqual(decision['next'], 'OWNER_REVIEW')
        self.assertEqual(self.case.step('replay', trusted=True), decision)
        extra = self.case.folder/'framing-2'
        extra.mkdir()
        (extra/'diagnose.reserved').touch()
        with self.assertRaises(ValueError):
            self.case.step('replay', trusted=True)
        self.assertEqual(self.case.calls.call_count, 2)

    def test_diagnosis_cannot_be_unstarted_with_a_fresh_budget(self):
        def unstarted(profile, body, stage, deadline):
            return dict(name=stage, request=body, started=timestamp(),
                        elapsed=0, state='NOT_STARTED')

        self.case.calls.side_effect = unstarted
        with self.assertRaises(ValueError):
            self.case.step('diagnose')
        self.case.calls.assert_called_once()
        self.assertTrue((self.case.one/'diagnose.reserved').is_file())
        self.assertFalse((self.case.one/'decision.json').exists())

    def test_passing_summary_cannot_mask_raw_failure(self):
        dump(self.case.one/'independent.json', self.reviewed_reference())
        raw = self.rows['integrated']
        raw.update(status='ERROR', errors=1, error_ids=[raw['ids'][0]])
        with self.assertRaisesRegex(ValueError, 'summary differs'):
            self.case.step('finish', trusted=True)

    def test_unreviewable_code_cannot_carry_qa(self):
        self.case.authorize()
        subject = self.case.step('write')['subject']
        self.case.review('source', subject, safe_to_run=False)
        dump(self.case.one/'independent.json', {})
        with self.assertRaisesRegex(ValueError, 'stage artifacts'):
            self.case.step('finish', trusted=True)

    def test_failed_write_rejects_stale_source(self):
        self.case.authorize()
        self.case.calls.side_effect = lambda p, b, s, d: dict(
            request=b, name=s, state='REQUEST_FAILED', started=timestamp(), elapsed=0.00001)
        self.case.step('write')
        (self.case.one/'frames.py').write_text('stale')
        with self.assertRaisesRegex(ValueError, 'stage artifacts'):
            self.case.step('finish')

    def test_pinned_resident_model_only(self):
        self.case.authorize()
        resident = dict(name=trial.MODEL, digest='other')
        self.case.env['/api/ps']['models'] = [resident]
        with self.assertRaisesRegex(ValueError, 'runtime'):
            self.case.step('write')
        resident['digest'] = trial.MODELS['7b']
        self.assertEqual(self.case.step('write')['metrics']['state'], 'COMPLETE')
        self.assertEqual(self.case.calls.call_count, 2)

    def test_strategy_copy_rejected_at_first_display_and_replay(self):
        self.case.authorize()
        subject = self.case.step('write')['subject']
        self.case.review('source', subject, safe_to_run=False)
        self.case.step('finish')

        def copied(*args):
            row = self.case.simulate(*args)
            message = row['response']['message']
            data = json.loads(message['content'])
            data['strategy'] = "Keep the arithmetic stream = carry + b''.join(chunks)"
            message['content'] = json.dumps(data)
            return row

        self.case.calls.side_effect = copied
        first = self.case.step('diagnose', 2)['metrics']
        self.assertEqual(first['state'], 'INVALID_PROPOSAL')
        decision = self.case.step('finish', 2)
        self.assertEqual(decision['calls'], [first])
        self.assertEqual(self.case.step('replay', 2), decision)
