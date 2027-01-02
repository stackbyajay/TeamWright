"""Final-output-only inference, state, ambiguity, evidence and durable review."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import engineering as eng, stream_repair as stream


def private(expected=1):
    module = ('import unittest\nfrom selector import selector\n'
              'class Ring(unittest.TestCase):\n'
              f'    def test_overflow(self): self.assertEqual(selector(14, 10), {expected})\n')
    return dict(tests={'test_ring.py': module}, inventory=('test_ring.Ring.test_overflow',),
                reviewer='independent')


class StreamTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / 'session'
        path = Path(__file__).resolve().parents[1] / 'examples/stream19/windows.json'
        self.job = json.loads(path.read_text())

    def run_job(self):
        return stream.run(self.home, **self.job)

    def test_predict_before_execution_and_preserve_other_sources(self):
        original = eng.run_suite
        def watch(*args, **kwargs):
            plan = json.loads((self.home / 'forecast.json').read_text())
            diagnosis = plan['diagnosis']
            self.assertEqual(diagnosis['target'], 'selector.py')
            self.assertEqual(diagnosis['original_trace'][1], [17, 68, 76])
            self.assertEqual(diagnosis['inferred_trace'][1], [1, 4, 12])
            return original(*args, **kwargs)
        with patch.object(eng, 'run_suite', side_effect=watch) as runner:
            result = self.run_job()
        self.assertEqual((result['attempts'], runner.call_count), (1, 4))
        self.assertEqual(result['first_divergence'], 1)
        self.assertEqual(result['status'], 'AWAITING_REVIEW')
        for filename in ('offset.py', 'location.py'):
            self.assertEqual(result['files'][filename], self.job['files'][filename])
        self.assertEqual(result['inferred_trace'][4], [1, 4, 12])

    def test_wrong_internal_forecast_blocks_even_with_right_final_prediction(self):
        original = stream._infer
        def false_internal(project):
            plan, proposed = original(project)
            plan['original_trace'][1][0] += 1
            return plan, proposed
        with patch.object(stream, '_infer', side_effect=false_internal):
            result = self.run_job()
        self.assertEqual(result['status'], 'PREDICTION_MISMATCH')
        self.assertEqual(result['attempts'], 0)
        self.assertEqual(result['files'], self.job['files'])

    def test_unconfirmed_repaired_trace_cannot_escape(self):
        original = stream._infer
        def faulty_prediction(project):
            plan, proposed = original(project)
            plan['inferred_trace'][1][1] += 1
            return plan, proposed
        with patch.object(stream, '_infer', side_effect=faulty_prediction):
            result = self.run_job()
        self.assertEqual((result['status'], result['attempts']), ('HOLD', 1))
        self.assertEqual(result['files'], self.job['files'])

    def test_multi_module_tie_explains_what_to_measure(self):
        self.job['files']['selector.py'] = 'def selector(s, e): return s + e'
        self.job['cases'] = [[14, [1, 1, 4], [68, 8, 24]], [0, [5, 12], [28, 12]]]
        result = self.run_job()
        self.assertEqual((result['status'], result['attempts']), ('AMBIGUOUS', 0))
        self.assertEqual(result['distinguish'], dict(index=1, stage='selector', values=[0, 16]))
        self.assertEqual(result['files'], self.job['files'])

    def test_no_explanation_no_attempt(self):
        self.job['cases'][0][2][0] = 999
        result = self.run_job()
        self.assertEqual((result['status'], result['attempts']), ('NO_MATCH', 0))

    def test_no_observed_failure_no_attempt(self):
        self.job['cases'] = [[0, [1, 1], [12, 12]]]
        with patch.object(eng, 'run_suite') as runner:
            self.assertEqual(self.run_job()['status'], 'NO_FAILURE')
            runner.assert_not_called()

    def test_non_integer_unordered_or_wrong_length_is_not_a_trace(self):
        for case in ([0, [1, 2], [1]], [0, [1], [True]], [False, [1], [1]],
                     [0, {1, 2}, [1, 2]], [0, [1], {2}], [0, [], []], [0, [2**129], [1]]):
            self.job['cases'] = [case]
            with self.assertRaises(ValueError):
                self.run_job()

    def test_unsupported_programs_do_not_execute(self):
        with patch.object(eng, 'run_suite') as runner:
            for bad in ['def selector(s,e): return int(s+e)', 'def selector(x): return x',
                        'def selector(s,e): return s << 200', 'def selector(s,e): return True',
                        'def selector(s,e): return s\nprint(1)']:
                self.job['files']['selector.py'] = bad
                self.assertEqual(self.run_job()['status'], 'UNSUPPORTED')
            runner.assert_not_called()

    def test_reopening_never_charges_another_submission(self):
        public = self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            self.assertEqual(self.run_job(), public)
            self.job['cases'].reverse()
            with self.assertRaisesRegex(ValueError, 'drift'):
                self.run_job()
            runner.assert_not_called()

    def test_crash_during_attempt_holds_original(self):
        original = eng.run_suite
        def kill(files, *args, **kwargs):
            if files != self.job['files']:
                raise KeyboardInterrupt
            return original(files, *args, **kwargs)
        with patch.object(eng, 'run_suite', side_effect=kill), self.assertRaises(KeyboardInterrupt):
            self.run_job()
        with patch.object(eng, 'run_suite') as runner:
            saved = self.run_job()
            self.assertEqual((saved['outcome'], saved['attempts']), ('INTERRUPTED', 1))
            self.assertEqual(saved['files'], self.job['files'])
            runner.assert_not_called()

    def test_public_suite_cannot_review_itself(self):
        public = self.run_job()
        suite, ids = stream._suite(stream._project(**self.job), public)
        for filename in ('test_stream.py', 'test_renamed.py'):
            source = '# rewrapped\n' + suite['test_stream.py']
            changed = [x.replace('test_stream', filename[:-3]) for x in ids]
            with self.assertRaisesRegex(ValueError, 'public checks'):
                stream.review(self.home, self.job, tests={filename: source},
                              inventory=changed, reviewer='someone')

    def test_review_veto_cannot_be_reversed_by_replacing_tests(self):
        public = self.run_job()
        held = stream.review(self.home, self.job, **private(2))
        self.assertEqual(held, dict(status='HOLD', files=self.job['files'], source=public['source']))
        with patch.object(eng, 'run_suite') as runner:
            self.assertEqual(held, stream.review(self.home, self.job, **private(2)))
            with self.assertRaisesRegex(ValueError, 'changed review plan'):
                stream.review(self.home, self.job, **private())
            runner.assert_not_called()

    def test_review_crash_cannot_resubmit(self):
        self.run_job()
        with patch.object(eng, 'run_suite', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            stream.review(self.home, self.job, **private())
        with patch.object(eng, 'run_suite') as runner:
            held = stream.review(self.home, self.job, **private())
            self.assertEqual(held['status'], 'HOLD')
            runner.assert_not_called()

    def test_successful_review_reopens_with_same_evidence(self):
        public = self.run_job()
        result = stream.review(self.home, self.job, **private())
        self.assertEqual(result['status'], 'AWAITING_HUMAN_REVIEW')
        self.assertEqual(result['source'], public['candidate'])
        with patch.object(eng, 'run_suite') as runner:
            self.assertEqual(stream.review(self.home, self.job, **private()), result)
            runner.assert_not_called()
        (self.home / 'review.pass').write_text('corrupt receipt')
        with self.assertRaisesRegex(ValueError, 'damaged'):
            stream.review(self.home, self.job, **private())
