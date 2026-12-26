"""Equal budgets, blinded handoffs and strict ordering. No live provider calls."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.dialogue import read, timestamp
from aura.engineering import digest
from aura.manager import dump
from aura.trace_compare import ARMS, evidence_block, prompt_pair, timeline
from tools import trace_study as study


class PairedPrompts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.scope = study.preview()

    def test_only_approved_trace_differentiates_diagnosis(self):
        for t in study.TASKS:
            job = study.assignment(t)[2]
            section = self.scope['tasks'][t]
            record = section['trace']
            for n in (1, 2):
                def build(a):
                    return study.build(a, record, 'diagnose', job, section['example'],
                                       n, previous='PRIOR')[1]
                pair = prompt_pair(build, job, record)
                self.assertEqual(pair, section['pairs'][str(n)])
                self.assertNotEqual(pair['ordinary'], pair['traced'])
                self.assertEqual(build('ordinary')['options']['num_predict'], 256)
                self.assertEqual(build('traced')['options']['num_predict'], 256)
                for arm in ARMS:
                    self.assertEqual(len(build(arm)['messages']), 2)
                    actual = str(build(arm)['messages'])
                    for method in job['private'].values():
                        self.assertNotIn(repr(method)[1:-1], actual)
                    self.assertNotIn('cause_verified', actual)

    def test_writes_are_identical_and_use_the_remainder(self):
        for task in study.TASKS:
            job = study.assignment(task)[2]
            record = self.scope['tasks'][task]['trace']
            for used in (1, 97, 256):
                a, b = [study.build(arm, record, 'write', job, record['public'], 1,
                                    {'strategy':'Apply the contract.'}, used) for arm in ARMS]
                self.assertEqual(a, b)
                self.assertEqual(a[1]['options']['num_predict'], 1024-used)
                content = a[1]['messages'][1]['content']
                self.assertNotIn(next(iter(job['files'].values())), content)
                self.assertNotIn(evidence_block(job, record), content)

    def test_trace_changes_follow_the_right_executed_line(self):
        job = study.assignment('framing')[2]
        record = deepcopy(self.scope['tasks']['framing']['trace'])
        text = timeline(job, record)
        self.assertIn('L14 -> L15: offset=1 (int)', text)
        self.assertIn('L16 -> L17: size=577 (int)', text)
        record['steps'][0]['code'] = 'wrong'
        with self.assertRaises(ValueError):
            timeline(job, record)

    def test_non_trace_treatment_change_rejected(self):
        job = study.assignment('pcm')[2]
        record = self.scope['tasks']['pcm']['trace']
        def altered(arm):
            body = study.build(arm, record, 'diagnose', job, record['public'], 1)[1]
            if arm == 'traced':
                body['options']['num_predict'] += 1
            return body
        with self.assertRaises(ValueError):
            prompt_pair(altered, job, record)

    def test_false_or_incomplete_reviewer_decisions(self):
        for v in (False, 1, None):
            with self.assertRaises(ValueError):
                study.check_cause(dict(mechanism=True, effect=v, correction=True, cause_verified=True))

    def test_controls_match_full_case_inventory(self):
        for task in study.TASKS:
            data = self.scope['tasks'][task]
            for suite, good in data['controls']['reference'].items():
                starter = data['controls']['starter'][suite]
                self.assertEqual(starter['ids'], good['ids'])
                self.assertEqual(good['status'],'PASS')
            self.assertEqual(sum(r['ran'] for r in data['controls']['starter'].values()), 30)
            self.assertGreater(sum(r['failures'] for r in data['controls']['starter'].values()), 0)

    def simulation(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)/'test'
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(study, 'preview', return_value=self.scope))
        self.inventory = {'/api/version':study.base.RUNTIME, '/api/ps':dict(models=[]),
                          '/api/tags':dict(models=[dict(name=study.base.MODEL,
                                                     digest=study.base.MODELS['7b'])])}
        self.enterContext(patch.object(study.base,'inventory',side_effect=self.inventory.__getitem__))
        self.model = self.enterContext(patch.object(study.base,'timed_call',side_effect=self.synthetic))
        study.lock(self.folder, study.REPLY, digest(self.scope))

    def synthetic(self, profile, body, stage, deadline):
        self.assertEqual(stage, 'diagnose')
        witness, = [row['example'] for row in self.scope['tasks'].values()
                    if row['example']['call'] in body['messages'][1]['content']]
        data = dict(observed=witness['observed'], expected=witness['expected'],
                    cause='Synthetic symptom.', strategy='Synthetic strategy.')
        when = timestamp()
        reply = dict(model=profile['model'], created_at=when, done=True, done_reason='stop',
                     prompt_eval_count=140, eval_count=80, total_duration=200, load_duration=10,
                     message=dict(role='assistant', content=json.dumps(data)))
        return dict(name=stage, started=when, request=body, elapsed=.000001,
                    state='RECEIVED', response=reply)

    def run_until_review(self):
        return study.campaign(self.folder, live=True)

    def reject(self, event):
        self.assertEqual(event['wait'], 'cause')
        inbox = self.folder/'blind'/event['packet']
        packet = read(inbox/'packet.json')
        self.assertEqual(set(packet), {'contract','public','task','subject','original','diagnosis'})
        dump(inbox/'cause.review.json', dict(at=timestamp(), reviewer='independent-verifier',
             subject=packet['subject'], mechanism=False, effect=False, correction=False,
             cause_verified=False, rationale='Fixture rejection.'))
        (inbox/'ready').touch()

    def test_full_negative_path_reuses_no_approval_or_stage(self):
        self.simulation()
        for step in range(12):
            event = self.run_until_review()
            self.assertEqual((self.folder/'comparison.json').exists(), step >= 8)
            self.assertEqual(self.run_until_review(), event)
            self.assertEqual(self.model.call_count, step+1)
            self.reject(event)
        saved = self.run_until_review()
        self.assertEqual(study.campaign(self.folder), saved)
        self.assertEqual(self.model.call_count, 12)
        self.assertEqual([r['next'] for r in saved['attempts']], ['RETRY','ESCALATE']*6)
        self.assertTrue(all(not r['qualified'] for r in saved['attempts']))
        (self.folder/'comparison.json').write_text('{}')
        with self.assertRaises(ValueError):
            study.campaign(self.folder)

    def test_unmatched_arm_lock_stops_before_transport(self):
        self.simulation()
        p = self.folder/'traced/approval.json'
        p.write_text(json.dumps(dict(read(p),arm='ordinary')))
        with self.assertRaises(ValueError):
            self.run_until_review()
        self.assertEqual(self.model.call_count,0)

    def test_unapproved_holdout_attempt_blocks_earlier_dispatch(self):
        self.simulation()
        (self.folder/'traced/loadcurve-1').mkdir()
        with self.assertRaises(ValueError):
            self.run_until_review()
        self.assertEqual(self.model.call_count,0)

    def test_blind_binds_the_same_packet_after_review(self):
        self.simulation()
        event = self.run_until_review()
        self.reject(event)
        self.run_until_review()
        inbox = self.folder/'blind'/event['packet']
        packet = read(inbox/'packet.json')
        packet['arm'] = 'revealed'
        (inbox/'packet.json').write_text(json.dumps(packet))
        with self.assertRaisesRegex(ValueError,'blind packet changed'):
            self.run_until_review()
        self.assertEqual(self.model.call_count, 2)

    def test_unreviewed_inference_and_missing_results_are_distinct(self):
        from tools.trace_results import totals
        failure = dict(task='m', calls=[dict(stage='diagnose', seconds=2.5, state='REQUEST_FAILED')],
                       qualified=False)
        report = totals([failure])
        self.assertIsNone(report['output_tokens'])
        self.assertEqual(report['independently_tested'], 0)
        self.assertEqual(report['model_calls'], 1)
        self.assertEqual(report['accepted'], 0)

    def test_rollup_distinguishes_retries_from_tasks(self):
        from tools.trace_results import totals
        diag = dict(stage='diagnose', tokens=90, seconds=2.5, prompt_tokens=210)
        first = dict(task='m', qualified=False, calls=[diag], gate=dict(permit_write=False))
        second = dict(first, qualified=True, source_sha256='fixture', qa='fixture',
                      calls=[diag,dict(diag, stage='write',tokens=122)],
                      gate=dict(permit_write=True, trace=dict(matches=True)))
        report = totals([first, second])
        self.assertEqual(report, dict(tasks=1, attempts=2, model_calls=3, seconds=7.5,
            output_tokens=302, prompt_tokens=630, values_matched=1, accepted=1,
            implementations=1, submissions=1, independently_tested=1, qualified=1))

    def test_synthetic_positive_to_owner_uses_inspected_reference_only(self):
        self.simulation()
        engine = study.Arm(self.folder, 'ordinary', 'pcm', read(self.folder/'approval.json'))
        reference = study.assignment('pcm')[3]
        name, = reference
        def propose(profile, body, stage, deadline):
            if stage == 'diagnose':
                return self.synthetic(profile, body, stage, deadline)
            self.assertEqual(profile['max_tokens'], 944)
            now = timestamp()
            reply = dict(model=profile['model'], created_at=now, done=True, done_reason='stop',
                         prompt_eval_count=300, eval_count=97, total_duration=100, load_duration=5,
                         message=dict(role='assistant', content=json.dumps(dict(source=reference[name]))))
            return dict(name='write', started=now, request=body, elapsed=.000001,
                        state='RECEIVED', response=reply)
        self.model.side_effect = propose
        def advance():
            return study.run_one(self.folder, engine, 1, trusted=True)
        def review(event, **fields):
            inbox = self.folder/'blind'/event['packet']
            packet = read(inbox/'packet.json')
            dump(inbox/(event['wait']+'.review.json'),dict(at=timestamp(),
                reviewer='independent-verifier',subject=packet['subject'], rationale='Test fixture',**fields))
            if 'module' in packet:
                self.assertEqual((inbox/packet['module']).read_bytes(), reference[name].encode())
                report = read(study.QA/'pcm-reference.json')
                dump(inbox/'independent.json',dict(report, utc=timestamp()))
            (inbox/'ready').touch()
        review(advance(), cause_verified=True, mechanism=True, effect=True, correction=True)
        event = advance()
        self.assertEqual(event['wait'],'source')
        review(event, safe_to_run=True, correct=True, complexity_met=True)
        decision = advance()
        self.assertEqual(decision['next'],'OWNER_REVIEW')
        self.assertEqual(decision['counts']['PASS'], 30)
        self.assertEqual(decision['regressions'], [])
        self.assertTrue(decision['complexity_met'])
        self.assertEqual(self.model.call_count,2)
        self.assertEqual(len(study.audit_review(self.folder, engine, 1, decision)),2)
        self.assertEqual(engine.act(1,'replay',True),decision)
