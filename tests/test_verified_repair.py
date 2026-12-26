"""No inference. All simulated successful code comes from the trusted controls."""
from copy import deepcopy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from aura.dialogue import read, timestamp
from aura.engineering import digest
from aura.manager import dump
from aura.repair import _example
from aura.verified import diagnosis_gate, verdict, route
from tools import verified_repair as trial


class Policy(unittest.TestCase):
    def test_raises_witness_has_one_literal_call(self):
        job = dict(files={'mod.py': ''}, public={'test_x.py':
            'from mod import work\nclass T:\n def test_a(self):\n'
            '  with self.assertRaises(ValueError):\n   work(True)\n'})
        failures = ['test_x.T.test_a']
        self.assertEqual(_example(job, failures)[-2:], ('True', 'ValueError'))
        for pattern, value in [('True', 'flag'), ('True', 'flag=True'), ('True', 'f()'),
                               ('ValueError', 'Exception'), ('work(True)', 'work(True)\n   work(False)'),
                               ('ValueError):', 'ValueError) as exc:'), ('work(True)', 'other(True)')]:
            invalid = deepcopy(job)
            invalid['public']['test_x.py'] = job['public']['test_x.py'].replace(pattern, value)
            with self.assertRaises(ValueError):
                _example(invalid, failures)

    def test_cause_and_trace_both_required(self):
        test = dict(observed='1', expected='ValueError')
        for cause in (False, True):
            for expected in ('1', 'ValueError'):
                gate = diagnosis_gate(test, dict(test, expected=expected), cause_verified=cause)
                self.assertEqual(gate['permit_write'], cause and expected == 'ValueError')
        with self.assertRaises(ValueError):
            diagnosis_gate(test, test, cause_verified=1)

    def test_regressions_across_suites_and_complexity(self):
        old = {'x/public': {'a':'FAIL'}, 'x/private': {'b':'PASS'}, 'integrated': {'c':'PASS'}}
        changed = deepcopy(old)
        changed['x/public']['a'] = 'PASS'
        changed['x/private']['b'] = 'ERROR'
        v = verdict(old, changed, changed, linear=True, correct=True)
        self.assertFalse(v['qualified'])
        self.assertEqual(v['restored'], ['x/public/a'])
        self.assertEqual(v['regressions'], ['x/private/b'])
        changed['x/private']['b'] = 'PASS'
        for linear in (False, True):
            for correct in (False, True):
                self.assertEqual(verdict(old, changed, changed, linear=linear, correct=correct)['qualified'],
                                 linear and correct)
        for invalid in (old, {}, dict(changed, integrated={'c':'NOT_TESTED'}),
                        dict(changed, integrated={'d':'PASS'})):
            with self.assertRaises(ValueError):
                verdict(old, changed, invalid, linear=True, correct=True)
        with self.assertRaises(ValueError):
            verdict(old, {}, {}, linear=True, correct=True)

    def test_attempt_bounds(self):
        for value in (0, 3, True, 1.0, '2'):
            with self.assertRaises(ValueError):
                route(value, False)
        self.assertEqual(route(1, True), 'OWNER_REVIEW')
        self.assertEqual(route(1, False), 'RETRY')
        self.assertEqual(route(2, False), 'ESCALATE')


class Trial(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scope = trial.preview()
        cls.task = 'framing'
        cls.example = cls.scope['tasks'][cls.task]['example']
        cls.job, cls.ref = trial.assignment(cls.task)[2:]

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/'run'
        self.one = self.folder/'framing-1'
        self.enterContext(patch.object(trial, 'controls', side_effect=self.scope['tasks'].__getitem__))
        self.env = {'/api/version': trial.RUNTIME, '/api/ps': {'models': []},
                    '/api/tags': {'models': [dict(name=trial.MODEL, digest=trial.MODELS['7b'])]}}
        self.enterContext(patch.object(trial, 'inventory', side_effect=self.env.__getitem__))
        self.calls = self.enterContext(patch.object(trial, 'timed_call', side_effect=self.simulate))
        trial.lock(self.folder, 'Yes', digest(self.scope))

    def simulate(self, profile, body, stage, deadline):
        values = dict(self.example, cause='Fixture explanation', strategy='Fixture strategy',
                      source=self.ref['frames.py'])
        data = {key: values[key] for key in body['format']['required']}
        start = timestamp()
        response = dict(model=profile['model'], created_at=start, done=True, done_reason='stop',
                        prompt_eval_count=321, eval_count=96, total_duration=100, load_duration=5,
                        message=dict(role='assistant', content=json.dumps(data)))
        return dict(name=stage, started=start, request=body, elapsed=.000001,
                    state='RECEIVED', response=response)

    def step(self, action, attempt=1, trusted=False):
        return trial.step(self.folder, self.task, attempt, action, trusted=trusted)

    def review(self, name, subject, **fields):
        dump(self.one/(name+'.review.json'), dict(reviewer='independent-verifier',
             at=timestamp(), subject=subject, rationale='Fixture only', **fields))

    def authorize(self, accepted=True):
        self.review('cause', self.step('diagnose')['subject'], cause_verified=accepted)

    def test_controls(self):
        for task, expected in [('pcm', 5), ('framing', 8)]:
            scope = self.scope['tasks'][task]
            self.assertEqual(sum(row['failures'] for row in scope['controls']['starter'].values()), expected)
            self.assertEqual(sum(row['ran'] for row in scope['controls']['reference'].values()), 30)
        self.assertEqual(self.scope['tasks']['pcm']['example']['expected'], 'ValueError')

    def test_no_silent_approval_or_early_retry(self):
        for reply in ('', 'No', 'yes but change it'):
            with self.assertRaises(ValueError):
                trial.lock(self.folder/'other', reply, digest(self.scope))
        with self.assertRaises(ValueError):
            trial.lock(self.folder/'other', 'Yes', 'different')
        with self.assertRaises(FileNotFoundError):
            self.step('diagnose', 2)
        self.assertEqual(self.calls.call_count, 0)

    def test_no_hidden_data_or_old_source_in_write(self):
        self.authorize()
        self.step('write')
        self.assertEqual([c.args[0]['max_tokens'] for c in self.calls.call_args_list], [256, 928])
        for call in self.calls.call_args_list:
            prompt = str(call.args[1]['messages'])
            for private in self.job['private'].values():
                self.assertNotIn(repr(private)[1:-1], prompt)
            self.assertNotIn('independent.json', prompt)
        self.assertNotIn(self.job['files']['frames.py'], self.calls.call_args.args[1]['messages'][1]['content'])

    def test_gate_blocks_inaccurate_cause_and_consumes_attempt(self):
        self.authorize(False)
        with self.assertRaises(ValueError):
            self.step('write')
        with self.assertRaises(ValueError):
            self.step('diagnose')
        self.assertEqual(self.step('finish')['next'], 'RETRY')
        result = self.step('diagnose', 2)
        dump(self.folder/'framing-2/cause.review.json', dict(
            reviewer='independent-verifier', at=timestamp(), subject=result['subject'],
            cause_verified=False, rationale='fixture'))
        self.assertEqual(self.step('finish', 2)['next'], 'ESCALATE')
        self.assertEqual(self.calls.call_count, 2)

    def test_positive_handoff_and_source_byte_replay(self):
        self.authorize()
        subject = self.step('write')['subject']
        self.review('source', subject, safe_to_run=True, linear=True, correct=True)
        control = read(trial.QA/'framing-reference.json')
        dump(self.one/'independent.json', dict(control, utc=timestamp()))
        with self.assertRaisesRegex(ValueError, 'trusted execution'):
            self.step('finish')
        decision = self.step('finish', trusted=True)
        self.assertEqual(decision['next'], 'OWNER_REVIEW')
        self.assertEqual(decision['counts']['PASS'], 30)
        self.assertEqual(len(decision['restored']), 8)
        self.assertEqual(decision['regressions'], [])
        self.assertEqual(self.step('replay', trusted=True), decision)
        with self.assertRaises(ValueError):
            self.step('diagnose', 2, trusted=True)
        target = self.one/'frames.py'
        target.write_bytes(target.read_bytes() + b'\n')
        with self.assertRaisesRegex(ValueError, 'differs from the model'):
            self.step('replay', trusted=True)
        self.assertEqual(self.calls.call_count, 2)

    def test_previous_source_requires_prose_and_no_private_messages(self):
        self.authorize()
        subject = self.step('write')['subject']
        self.review('source', subject, safe_to_run=True, linear=False, correct=True)
        control = read(trial.QA/'framing-reference.json')
        dump(self.one/'independent.json', dict(control, utc=timestamp()))
        first = self.step('finish', trusted=True)
        self.assertEqual(first['next'], 'RETRY')
        self.assertEqual(first['counts']['PASS'], 30)
        self.assertFalse(first['qualified'])
        self.step('diagnose', 2, trusted=True)
        body = self.calls.call_args.args[1]
        self.assertIn(self.ref['frames.py'], body['messages'][1]['content'])
        self.assertNotIn('independent-verifier', json.dumps(body))
        self.assertNotIn('linear":false', json.dumps(body))

    def test_no_write_after_bad_timing_or_review(self):
        receipt = self.step('diagnose')
        self.review('cause', receipt['subject']+'x', cause_verified=True)
        with self.assertRaisesRegex(ValueError, 'independent review'):
            self.step('write')
        self.assertEqual(self.calls.call_count, 1)

    def test_no_model_proposal_execution_on_source_rejection(self):
        self.authorize()
        subject = self.step('write')['subject']
        self.review('source', subject, safe_to_run=False)
        with patch.object(trial, 'score', side_effect=AssertionError('should not run')):
            self.assertEqual(self.step('finish', trusted=True)['state'], 'REJECTED_BEFORE_EXECUTION')

    def test_premature_timeout_does_not_count_as_a_decision(self):
        def timeout(profile, body, stage, deadline):
            return dict(name=stage, request=body, started=timestamp(), elapsed=.000001, state='TIMEOUT')
        self.calls.side_effect = timeout
        with self.assertRaisesRegex(ValueError, 'premature timeout'):
            self.step('diagnose')
        with self.assertRaises(ValueError):
            self.step('diagnose')
        self.assertEqual(self.calls.call_count, 1)
        self.assertFalse((self.one/'decision.json').exists())
