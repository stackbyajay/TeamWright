"""Offline controls for score aggregation, serial timing and raw reply routing."""
from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import bench_audio, human_eval, providers, scorecard
from aura.engineering import digest


DATA = Path(__file__).resolve().parents[1] / 'vendor' / 'human-eval' / 'HumanEval.jsonl.gz'
MODEL = dict(name='fixture:1', digest='1' * 64)
AUDIO = [
    '{"expression":"(i+1)%8","reason":"precedence"}',
    '{"load":"acquire","store":"release"}',
    'not JSON',
    'The audio device ran out of samples.',
    '{"order":["R","F","I","U","S"],"accept":"all"}',
]
TEACHING = [True, False, True, False, True]


class Scorecard(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(providers, '_request', side_effect=AssertionError('offline only')))
        self.fixtures('audio-1', bench_audio.TASKS, AUDIO)

    def fixtures(self, suite, names, answers):
        tasks, rows = [], []
        for index, (name, raw) in enumerate(zip(names, answers, strict=True), 1):
            tasks.append(dict(task=name, body=dict(model=MODEL['name'])))
            reply = dict(model=MODEL['name'], done=True, done_reason='stop',
                         message=dict(role='assistant', content=raw),
                         eval_count=20, eval_duration=index*1_000_000_000)
            rows.append(dict(task=name, status='RETURNED', seconds=11.0, reply=reply))
        self.plan = dict(suite=suite, model=MODEL.copy(), tasks=tasks)
        self.calls = dict(lock=digest(self.plan), seconds=120.0, rows=rows)

    def human(self):
        self.fixtures('humaneval-0-9', human_eval.tasks(DATA), ['    return False\n'] * 10)

    def write(self):
        lock = dict(plan=self.plan, id=digest(self.plan))
        for file, data in [('lock.json', lock), ('calls.json', self.calls)]:
            (self.folder / file).write_text(json.dumps(data))

    def score(self, teaching=TEACHING, dataset=None):
        self.write()
        return scorecard.score(self.folder, teaching=teaching, dataset=dataset)

    def test_points_use_all_tasks_and_generation_uses_summed_durations(self):
        value = self.score()
        self.assertEqual([r['score'] for r in value['rows']], [10, 4, 0, 6, 10])
        self.assertEqual(value['rows'][3]['checks'], TEACHING)
        self.assertEqual((value['points'], value['possible'], value['score_out_of_10']), (30, 50, 6))
        self.assertEqual(value['counts'], dict(planned=5, completed=5, graded=5, solved=2, failed=3,
                                               errors=0, timeouts=0, blocked=0, measured=5))
        self.assertEqual((value['eval_count'], value['eval_duration']), (100, 15_000_000_000))
        self.assertAlmostEqual(value['tokens_per_second'], 100/15)
        self.assertEqual(value['rows'][1]['tokens_per_second'], 10)
        self.assertEqual((value['completed_per_minute'], value['solved_per_minute']), (2.5, 1))
        self.assertEqual(value['seconds'], 120)
        self.assertNotIn(AUDIO[3], json.dumps(value))
        self.assertEqual(scorecard.score(self.folder, teaching=TEACHING), value)

    def test_timeout_and_error_count_without_grading_late_bytes(self):
        self.calls['rows'][0]['status'] = 'TIMEOUT'
        self.calls['rows'][1].update(status='ERROR', reply=None)
        value = self.score()
        self.assertEqual([r['score'] for r in value['rows']], [None, None, 0, 6, 10])
        self.assertEqual((value['points'], value['possible'], value['score_out_of_10']), (16, 50, 3.2))
        self.assertEqual(value['counts'], dict(planned=5, completed=3, graded=3, solved=1, failed=2,
                                               errors=1, timeouts=1, blocked=0, measured=3))
        self.assertIsNone(value['tokens_per_second'])
        self.assertEqual((value['completed_per_minute'], value['solved_per_minute']), (1.5, 0.5))

    def test_unattempted_work_has_no_scores_or_rates(self):
        for row in self.calls['rows']:
            row.update(status='BLOCKED', reply=None, seconds=0)
        value = self.score(None)
        self.assertEqual((value['counts']['planned'], value['counts']['blocked']), (5, 5))
        for key in ('score_out_of_10', 'points', 'completed_per_minute', 'solved_per_minute',
                    'tokens_per_second'):
            self.assertIsNone(value[key])
        with self.assertRaises(ValueError):
            self.score(TEACHING)

    def test_partial_or_invalid_telemetry_never_becomes_a_whole_run_rate(self):
        for key in ('eval_duration', 'eval_count'):
            for bad in (None, -1, True, 0, '5', 1.5):
                with self.subTest(key=key, bad=bad):
                    reply = self.calls['rows'][0]['reply']
                    with patch.dict(reply, {key:bad}):
                        value = self.score()
                    self.assertEqual(value['counts']['measured'], 4)
                    self.assertIsNone(value['rows'][0]['tokens_per_second'])
                    self.assertIsNone(value['tokens_per_second'])
                    self.assertEqual(value['points'], 30)

    def test_timing_is_separate_from_correctness(self):
        for seconds in (-1, False, float('nan'), float('inf'), 54):
            with self.subTest(seconds=seconds), patch.dict(self.calls, seconds=seconds):
                with self.assertRaises(ValueError):
                    self.score()
        self.calls['rows'][1]['seconds'] = 0
        value = self.score()
        self.assertIsNone(value['completed_per_minute'])
        self.assertIsNone(value['solved_per_minute'])
        self.assertEqual(value['points'], 30)

    def test_manual_teaching_requires_five_actual_booleans_for_a_returned_task(self):
        for invalid in [None, '10101', [True]*4, [True]*6, [1]*5, [None]*5]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.score(invalid)
        self.calls['rows'][3].update(status='ERROR', reply=None)
        self.assertEqual(self.score(None)['counts']['errors'], 1)
        with self.assertRaises(ValueError):
            self.score(TEACHING)

    def test_teaching_credit_requires_content_and_obeys_the_word_limit(self):
        message = self.calls['rows'][3]['reply']['message']
        message['content'] = '  \n\t  '
        with self.assertRaisesRegex(ValueError, 'empty teaching'):
            self.score([True, False, False, False, False])
        self.assertEqual(self.score([False]*5)['rows'][3]['score'], 0)
        message['content'] = 'word\t' * 60
        self.assertEqual(self.score([True]*5)['rows'][3]['score'], 10)
        message['content'] += 'extra'
        with self.assertRaisesRegex(ValueError, '60-word'):
            self.score(TEACHING)
        self.assertEqual(self.score([True]*4 + [False])['rows'][3]['score'], 8)

    def test_binding_and_exact_order_checked_before_any_grading(self):
        self.human()
        baseline = deepcopy((self.plan, self.calls))
        with patch.object(human_eval, 'grade') as grade:
            for change in ('lock', 'plan', 'omit', 'duplicate', 'wrong_order', 'both_reordered', 'unknown'):
                self.plan, self.calls = deepcopy(baseline)
                rows = self.calls['rows']
                if change == 'lock':
                    self.calls['lock'] = 'a' * 64
                elif change == 'plan':
                    self.plan['model']['digest'] = '2' * 64
                elif change == 'omit':
                    rows.pop()
                elif change == 'duplicate':
                    rows[-1] = rows[0]
                elif change == 'wrong_order':
                    rows.reverse()
                elif change == 'both_reordered':
                    rows.reverse()
                    self.plan['tasks'].reverse()
                    self.calls['lock'] = digest(self.plan)
                else:
                    rows[-1]['status'] = 'PASS'
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.score(None, DATA)
            grade.assert_not_called()

    def test_wrong_model_nonassistant_or_tool_call_has_no_credit(self):
        reply = self.calls['rows'][-1]['reply']
        message = reply['message']
        for change in (dict(model='other'), dict(done=False), dict(tool_calls=[]),
                       dict(message=dict(message, role='user')),
                       dict(message=dict(message, tool_calls=[{}])),
                       dict(message=dict(message, content=None))):
            with self.subTest(change=change), patch.dict(reply, change), self.assertRaises(ValueError):
                self.score()

    def test_humaneval_preserves_raw_body_and_verifier_errors(self):
        self.human()
        results = [dict(status='PASS', reason='ALL_ASSERTIONS_PASSED'),
                   dict(status='ERROR', reason='UNSUPPORTED_SYNTAX')]
        results.extend([dict(status='FAIL', reason='ASSERTION_FAILED')]*8)
        with patch.object(human_eval, 'grade', side_effect=results) as grade:
            value = self.score(None, DATA)
        self.assertEqual(grade.call_count, 10)
        self.assertEqual(grade.call_args_list[0].args, (DATA, 'HumanEval/0', '    return False\n'))
        self.assertEqual((value['points'], value['possible'], value['score_out_of_10']), (10, 100, 1))
        self.assertEqual([r['score'] for r in value['rows'][:3]], [10, None, 0])
        self.assertEqual(value['rows'][1]['reason'], 'UNSUPPORTED_SYNTAX')
        self.assertEqual(value['counts']['completed'], 10)
        self.assertEqual(value['counts']['graded'], 9)
        self.assertEqual(value['counts']['errors'], 1)
        self.assertEqual(value['counts']['failed'], 8)

    def test_cli_produces_only_json_and_rejects_invalid_review(self):
        self.write()
        output = StringIO()
        with redirect_stdout(output):
            scorecard.main([str(self.folder), '--teaching', '10101'])
        self.assertEqual(json.loads(output.getvalue()), self.score())
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit):
            scorecard.main([str(self.folder), '--teaching', '10X01'])
