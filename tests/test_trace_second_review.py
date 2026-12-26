"""Exercise campaign boundaries with an offline fixture and no source execution."""
from datetime import timedelta
import unittest
from unittest.mock import patch

from aura.dialogue import timestamp
from aura.manager import dump
from tests import test_trace_adversarial as fixtures
from tools import trace_results, trace_study as study


class StudyBoundaries(unittest.TestCase):
    def setUp(self):
        self.run_fixture = fixtures.TraceResume()
        self.addCleanup(self.run_fixture.doCleanups)
        self.run_fixture.setUp()

    def test_unstarted_write_is_neither_a_call_nor_unknown_usage(self):
        f = self.run_fixture
        early = (f.past + timedelta(seconds=1)).isoformat()
        with patch.object(study.base, 'timestamp', return_value=early):
            f.cause()

        def expired(profile, body, stage, deadline):
            self.assertLess(deadline, study.base.time.monotonic())
            return dict(name=stage, started=timestamp(), request=body,
                        elapsed=0, state='NOT_STARTED')

        f.calls.side_effect = expired
        row = study.run_one(f.folder, f.engine, 1, trusted=False)
        self.assertEqual(row['calls'][1]['state'], 'NOT_STARTED')
        counts = trace_results.totals([row])
        self.assertEqual((counts['model_calls'], counts['implementations'],
                          counts['prompt_tokens'], counts['output_tokens']), (1, 0, 300, 90))

    def test_ready_packet_is_not_regenerated_after_loss(self):
        f = self.run_fixture
        inbox = f.cause()
        (inbox/'packet.json').unlink()
        with self.assertRaises((FileNotFoundError, ValueError)):
            f.advance()
        self.assertFalse((inbox/'packet.json').exists())
        self.assertEqual(f.calls.call_count, 1)

    def test_inconsistent_blind_packet_stops_before_write(self):
        f = self.run_fixture
        (f.cause()/'unexpected.txt').touch()
        with self.assertRaises(ValueError):
            f.advance()
        self.assertEqual(f.calls.call_count, 1)

    def test_wrong_qa_is_rejected_before_archiving(self):
        f = self.run_fixture
        f.cause()
        inbox = f.review(f.advance(), 'source', safe_to_run=True, correct=False,
                         complexity_met=False)
        dump(inbox/'independent.json', {'valid': False})
        with self.assertRaises(ValueError):
            f.advance()
        self.assertFalse((f.one/'independent.json').exists())
        self.assertFalse((f.one/'source.review.json').exists())
        self.assertEqual(f.calls.call_count, 2)

    def test_truncated_context_cannot_proceed_to_cause_review(self):
        f = self.run_fixture

        def truncated(*args):
            row = f.simulate(*args)
            row['response']['truncated'] = True
            return row

        f.calls.side_effect = truncated
        try:
            result = study.run_one(f.folder, f.engine, 1, trusted=False)
        except ValueError:
            # Explicitly blocking the study also prevents an invalid comparison.
            pass
        else:
            self.assertNotIn('wait', result)
            self.assertFalse(result['qualified'])
        self.assertFalse((f.folder/'blind').exists())
        self.assertEqual(f.calls.call_count, 1)
