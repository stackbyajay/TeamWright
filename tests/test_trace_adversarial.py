"""Offline interruption and ordering checks using one inspected public starter."""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura.dialogue import read, timestamp
from aura.engineering import digest
from aura.manager import dump
from tools import trace_study as study
from tools import verified_repair as base


class TraceResume(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(dir=study.ROOT)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/'synthetic'
        fixture = study.assignment('framing')
        self.job = fixture[2]
        self.trace = study.capture('framing', self.job)
        self.example = self.trace['public']
        section = dict(trace=self.trace, example=self.example, complexity_field='complexity_met')
        scope = dict(protocol=study.PROTOCOL, inputs={}, tasks={k: section for k in study.TASKS})
        for obj in (study, study.Arm):
            self.enterContext(patch.object(obj, 'assignment', return_value=fixture))
        self.enterContext(patch.object(study, 'inputs', return_value={}))
        self.enterContext(patch.object(study, 'preview', return_value=scope))
        for obj in (base, study):
            self.enterContext(patch.object(obj, 'note'))
        self.enterContext(patch.object(base, 'score', side_effect=AssertionError('no execution')))
        env = {'/api/version': base.RUNTIME, '/api/ps': {'models': []},
               '/api/tags': {'models': [dict(name=base.MODEL, digest=base.MODELS['7b'])]}}
        self.enterContext(patch.object(base, 'inventory', side_effect=env.__getitem__))
        self.calls = self.enterContext(patch.object(base, 'timed_call', side_effect=self.simulate))
        self.strategy = 'Retain incomplete input for the next chunk.'
        self.incomplete = 0
        self.source = 'def decode(chunks):\n    fabricated_token = chunks\n    return fabricated_token\n'
        self.past = datetime.now(timezone.utc) - timedelta(seconds=base.SECONDS+10)
        with patch.object(study, 'timestamp', return_value=self.past.isoformat()):
            study.lock(self.folder, study.REPLY, digest(scope))
        task, arm = study.ORDER[0]
        self.engine = study.Arm(self.folder, arm, task, read(self.folder/'approval.json'))
        self.one = self.engine.folder/f'{task}-1'

    def simulate(self, profile, body, stage, deadline):
        start = base.timestamp()
        row = dict(name=stage, started=start, request=body, elapsed=.000001)
        if self.calls.call_count <= self.incomplete:
            return dict(row, state='REQUEST_FAILED')
        values = dict(self.example, cause='Fixture only', strategy=self.strategy, source=self.source)
        data = {k: values[k] for k in body['format']['required']}
        reply = dict(model=profile['model'], created_at=start, done=True, done_reason='stop',
                     prompt_eval_count=300, eval_count=90, total_duration=100, load_duration=5,
                     message=dict(role='assistant', content=json.dumps(data)))
        return dict(row, state='RECEIVED', response=reply)

    def advance(self):
        return study.campaign(self.folder, live=True)

    def review(self, waiting, kind, **fields):
        self.assertEqual(waiting['wait'], kind)
        inbox = self.folder/'blind'/waiting['packet']
        dump(inbox/(kind+'.review.json'), dict(reviewer='independent-verifier', at=timestamp(),
             subject=read(inbox/'packet.json')['subject'], rationale='Fixture', **fields))
        (inbox/'ready').touch()
        return inbox

    def cause(self):
        return self.review(self.advance(), 'cause', cause_verified=True,
                           mechanism=True, effect=True, correction=True)

    def test_only_diagnosis_receives_the_measured_steps(self):
        suffix = study.evidence_block(self.job, self.trace)
        for n in (1, 2):
            def make(arm, stage):
                return study.build(arm, self.trace, stage, self.job, self.example, n,
                                   dict(strategy=self.strategy), 90, self.source)
            plain, traced = [make(arm, 'diagnose') for arm in study.ARMS]
            user = traced[1]['messages'][1]
            self.assertTrue(user['content'].endswith(suffix))
            user['content'] = user['content'][:-len(suffix)]
            self.assertEqual(plain, traced)
            self.assertEqual(self.source in user['content'], n == 2)
            self.assertNotIn(suffix, user['content'])
            write, second = [make(arm, 'write') for arm in study.ARMS]
            self.assertEqual(write, second)
            self.assertEqual(write[1]['options']['num_predict'], base.TOKENS-90)
            for text in (suffix, self.source, self.job['files']['frames.py']):
                self.assertNotIn(text, write[1]['messages'][1]['content'])

    def test_resumption_checks_original_bytes_before_blind_review(self):
        inbox = self.cause()
        study.accept_review(self.one, inbox, 'cause')
        self.engine.act(1, 'write', False)
        (self.one/'frames.py').write_text('changed_before_review = True\n')
        with self.assertRaises(ValueError):
            self.advance()
        self.assertFalse(list((self.folder/'blind').rglob('frames.py')))
        self.assertEqual(self.calls.call_count, 2)

    def test_resume_rejects_copied_retry_before_requesting_review(self):
        self.cause()
        inbox = self.review(self.advance(), 'source', safe_to_run=False)
        study.accept_review(self.one, inbox, 'source')
        self.engine.act(1, 'finish', False)
        self.strategy = 'Keep fabricated_token = chunks in the handoff.'
        first = self.engine.act(2, 'diagnose', False)['metrics']
        self.assertEqual(first['state'], 'INVALID_PROPOSAL')
        decision = study.run_one(self.folder, self.engine, 2, trusted=False)
        self.assertEqual(decision.get('calls'), [first])
        self.assertEqual(decision['next'], 'ESCALATE')
        self.assertEqual(self.calls.call_count, 3)

    def test_no_recreating_missing_seal_once_validation_started(self):
        self.incomplete = 8
        self.assertEqual(self.advance()['wait'], 'cause')
        self.assertEqual(self.calls.call_count, 9)
        seal = self.folder/'comparison.json'
        seal.unlink()
        with self.assertRaises((FileNotFoundError, ValueError)):
            self.advance()
        self.assertFalse(seal.exists())
        self.assertEqual(self.calls.call_count, 9)

    def test_review_time_consumes_the_same_wall_budget(self):
        with patch.object(base, 'timestamp', return_value=(self.past + timedelta(seconds=1)).isoformat()):
            inbox = self.cause()
        study.accept_review(self.one, inbox, 'cause')
        def expired(profile, body, stage, deadline):
            self.assertLess(deadline, base.time.monotonic())
            return dict(name=stage, started=timestamp(), request=body, elapsed=0, state='NOT_STARTED')
        self.calls.side_effect = expired
        result = study.run_one(self.folder, self.engine, 1, trusted=False)
        self.assertEqual(result['calls'][1]['state'], 'NOT_STARTED')
        self.assertEqual(result['next'], 'RETRY')
        self.assertFalse((self.one/'frames.py').exists())

    def test_overlapping_arm_rejected_before_review(self):
        # Replay an interrupted stage which started before the last completed arm closed.
        self.incomplete = 2
        earlier = timestamp()
        def overlap(*args):
            row = self.simulate(*args)
            if self.calls.call_count == 3:
                row['started'] = row['response']['created_at'] = earlier
                row['elapsed'] = (datetime.now(timezone.utc) - datetime.fromisoformat(earlier)).total_seconds()
            return row
        self.calls.side_effect = overlap
        with self.assertRaises(ValueError):
            self.advance()
        self.assertFalse(list((self.folder/'blind').rglob('packet.json')))
        self.assertEqual(self.calls.call_count, 3)
