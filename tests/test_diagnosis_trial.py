"""No inference in tests. Only the previously inspected positive control is simulated."""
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
from tools import diagnosis_trial as trial


class Exercise(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.public = trial.controls()
        cls.approved = digest(trial.scope(cls.records, cls.public))
        _, _, cls.job, cls.ref = trial.current()

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'run'
        self.enterContext(redirect_stdout(io.StringIO()))
        self.enterContext(patch.object(trial, 'controls', return_value=(self.records, self.public)))
        self.env = {'/api/version': trial.RUNTIME, '/api/ps': {'models': []},
                    '/api/tags': {'models': [dict(name=trial.MODEL, digest=trial.MODELS['7b'])]}}
        self.enterContext(patch.object(trial, 'inventory', side_effect=self.env.__getitem__))
        self.calls = self.enterContext(patch.object(trial, 'timed_call', side_effect=self.simulate))

    def simulate(self, profile, body, stage, deadline):
        witness = self.public['example']
        answers = dict(observed=witness['observed'], expected=witness['expected'],
                       cause='Fixture cause', strategy='Fixture strategy', source=self.ref[trial.MODULE])
        result = {key: answers[key] for key in body['format']['required']}
        start = timestamp()
        response = dict(model=profile['model'], created_at=start, done=True, done_reason='stop',
                        prompt_eval_count=321, eval_count=96, total_duration=100, load_duration=5,
                        message=dict(role='assistant', content=json.dumps(result)))
        return dict(name=stage, started=start, request=body, elapsed=.000001,
                    state='RECEIVED', response=response)

    def lock(self):
        trial.lock(self.folder, self.approved, 'Yes')

    def run_both(self):
        self.lock()
        for arm in trial.ORDER:
            trial.generate(self.folder, arm)
        return trial.collect(self.folder)

    def test_controls_and_witness(self):
        self.assertEqual(self.public['example']['observed'], "([], b'cde')")
        self.assertEqual(self.public['example']['expected'], "([b'abcd'], b'e')")
        for label, failures in [('baseline', 11), ('reference', 0)]:
            rows = list(self.records[label]['suites'].values())
            self.assertEqual([r['ran'] for r in rows], [6, 18, 6])
            self.assertEqual(sum(r['failures'] for r in rows), failures)

    def test_approval_and_scope_drift(self):
        for reply in ('', 'no', 'maybe', 'yes but change budget'):
            with self.assertRaises(ValueError):
                trial.lock(self.folder, self.approved, reply)
        with self.assertRaises(ValueError):
            trial.lock(self.folder, 'stale', 'yes')
        self.assertFalse(self.folder.exists())
        self.lock()
        path = self.folder/'approval.json'
        record = read(path)
        record['scope']['public']['example']['observed'] = 'invented'
        path.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            trial.generate(self.folder, 'control')
        self.calls.assert_not_called()

    def test_model_inventory_and_reservation(self):
        self.lock()
        self.env['/api/ps']['models'] = ['warm']
        with self.assertRaises(ValueError):
            trial.generate(self.folder, 'control')
        self.assertFalse((self.folder/'control.started').exists())
        self.env['/api/ps']['models'] = []
        with self.assertRaises(FileNotFoundError):
            trial.generate(self.folder, 'measured')
        self.calls.side_effect = RuntimeError('interrupt')
        with self.assertRaises(RuntimeError):
            trial.generate(self.folder, 'control')
        with self.assertRaises(ValueError):
            trial.generate(self.folder, 'control')
        self.assertEqual(self.calls.call_count, 1)

    def test_fresh_context_and_equal_budget(self):
        data = self.run_both()
        self.assertEqual(len(self.calls.call_args_list), 3)
        pairs = [call.args[:2] for call in self.calls.call_args_list]
        self.assertEqual([p['max_tokens'] for p, b in pairs], [1024, 256, 928])
        conversations = ['\n'.join(m['content'] for m in b['messages']) for p, b in pairs]
        old = self.job['files'][trial.MODULE]
        for pos, text in enumerate(conversations):
            self.assertEqual(old in text, pos < 2)
            self.assertEqual(self.public['example']['observed'] in text, pos > 0)
            self.assertEqual('Fixture strategy' in text, pos == 2)
            self.assertNotIn('Fixture cause', text)
            for suite in ('packets/private', 'integrated'):
                for case in self.records['reference']['suites'][suite]['ids']:
                    self.assertNotIn(case.split('.')[-1], text)
            self.assertNotIn(self.ref[trial.MODULE], text)
        self.assertEqual(data['files'], {arm:self.ref for arm in trial.ORDER})
        for arm in trial.ORDER:
            self.assertTrue(data['profiles'][arm]['trace']['matches'])
            with self.assertRaises(ValueError):
                trial.generate(self.folder, arm)
        self.assertEqual(self.calls.call_count, 3)

    def test_failed_diagnosis_spends_no_implementation(self):
        def fail(*args):
            row = self.simulate(*args)
            if row['name'] == 'diagnose':
                row['response']['done_reason'] = 'length'
            return row
        self.calls.side_effect = fail
        record = self.run_both()
        self.assertEqual(len(self.calls.call_args_list), 2)
        self.assertEqual(record['files']['measured'], {})
        self.assertEqual(record['profiles']['measured']['state'], 'INVALID_PROPOSAL')

    def test_late_or_changed_receipts(self):
        self.run_both()
        approval = read(self.folder/'approval.json')
        actual = read(self.folder/'measured.json')
        for key, value in [('model','another'), ('eval_count', 257), ('created_at', '2099-01-01T00:00:00Z')]:
            altered = deepcopy(actual)
            altered['rows'][0]['call']['response'][key] = value
            with self.assertRaises(ValueError):
                trial.evaluate_arm(altered, approval, 'measured', trial.instant(approval['at']))
        altered = deepcopy(actual)
        altered['rows'][1]['call']['request']['messages'][1]['content'] += 'Hints'
        with self.assertRaises(ValueError):
            trial.evaluate_arm(altered, approval, 'measured', trial.instant(approval['at']))
        (self.folder/'measured.json').write_text(json.dumps(altered))
        with self.assertRaises(ValueError):
            trial.collect(self.folder)

    def test_no_old_body_in_prose_handoff(self):
        for strategy in [self.job['files'][trial.MODULE], 'text\nold source', 'def packetize(): pass',
                         'Use block = carry + chunk if i == 0 else chunk.', 'x = 105']:
            with self.assertRaises(ValueError):
                trial.request('write',self.job, self.public, dict(strategy=strategy), 90)

    def test_unusable_control_receipt_preserves_the_other_arm(self):
        def incomplete(*args):
            row = self.simulate(*args)
            if row['name'] == 'combined':
                row['response'] = {'model': trial.MODEL}
            return row
        self.calls.side_effect = incomplete
        report = self.run_both()
        self.assertEqual(report['profiles']['control']['state'], 'INVALID_RECEIPT')
        self.assertEqual(report['files']['control'], {})
        self.assertEqual(report['files']['measured'], self.ref)

    def test_diagnosis_survives_invalid_source(self):
        def wrong(*args):
            row = self.simulate(*args)
            if row['name'] == 'combined':
                msg = row['response']['message']
                msg['content'] = json.dumps(dict(json.loads(msg['content']),source='def :'))
            return row
        self.calls.side_effect = wrong
        report = self.run_both()
        self.assertEqual(report['profiles']['control']['state'], 'INVALID_PROPOSAL')
        self.assertTrue(report['profiles']['control']['trace']['matches'])
        self.assertFalse(report['files']['control'])

    def test_receipt_identity_and_assignment_clock(self):
        self.run_both()
        approval = read(self.folder/'approval.json')
        arm = read(self.folder/'measured.json')
        def evaluate():
            return trial.evaluate_arm(arm, approval, 'measured', trial.instant(approval['at']))[0]
        initial = evaluate()
        arm['rows'][0]['call']['response']['load_duration'] += 1
        self.assertNotEqual(evaluate()['receipt'], initial['receipt'])
        arm['seconds'] += 1
        with self.assertRaises(ValueError):
            evaluate()

    def test_prose_and_statement_boundaries(self):
        def template(strategy):
            return trial.request('write',self.job,self.public,dict(strategy=strategy), 56)
        template('Validate and slice')
        for bad in ('  x = 18',' '*12000+'X','A\x00B'):
            with self.assertRaises(ValueError):
                template(bad)

    def test_independent_frozen_controls(self):
        from tools import diagnosis_score as audit
        audit.check_controls(self.records)
        qa = self.folder.parent/'qa'
        qa.mkdir()
        name = 'positive'
        (qa/'positive.review.json').write_bytes((audit.QA/'positive.review.json').read_bytes())
        path = qa/'positive.json'
        for key in ('scope','issue','details','totals','missing'):
            result = read(audit.QA/'positive.json')
            suite = result['suites']['integrated']
            if key == 'scope':
                result['scope'] = 'other'
            elif key == 'issue':
                suite['issue'] = 'interrupted'
            elif key == 'details':
                suite['details'][suite['ids'][0]] = 'failed'
            elif key == 'totals':
                result['counts'] = {'PASS':True}
            else:
                del suite['cases'][suite['ids'][0]]
            path.write_text(json.dumps(result))
            with self.assertRaises(ValueError):
                audit.independent(qa, name, self.ref)

    def test_full_synthetic_replay_and_blind_handoff(self):
        from tools import diagnosis_score as audit
        self.run_both()
        root = self.folder.parent
        audit.blind(root)
        qa = root/'qa'
        qa.mkdir()
        with self.assertRaises(FileNotFoundError):
            audit.diagnoses(root)
        for label in audit.LABELS:
            record = dict(read(audit.QA/'positive.review.json'), utc=timestamp())
            path = qa/(label+'.review.json')
            trial.dump(path, record)
            fixture = dict(read(audit.QA/'positive.json'), utc=timestamp(),
                           review_sha256=audit.sha(path))
            trial.dump(qa/(label+'.json'), fixture)
        with self.assertRaises(FileNotFoundError):
            audit.measure(root, save=True)
        audit.diagnoses(root)
        path = root/'blind/diagnoses.json'
        handoff = read(path)
        for label in audit.LABELS:
            fixture = read(qa/(label+'.json'))
            review = dict(reviewer='independent-verifier', label=label,
                          source_digest=fixture['source_digest'], utc=timestamp(),
                          diagnosis_digest=digest(handoff['explanations'][label]),
                          reason='synthetic positive control', contract=True, diagnosis=True)
            trial.dump(qa/(label+'.verdict.json'), review)
        scores = audit.measure(root, save=True)
        self.assertEqual(scores, audit.measure(root))
        for item in scores['profiles'].values():
            self.assertEqual(item['decision'], 'ELIGIBLE_FOR_OWNER_REVIEW')
            self.assertEqual(item['counts']['PASS'], 30)
        vpath = qa/(audit.LABELS[0]+'.verdict.json')
        previous = vpath.read_bytes()
        vpath.write_text(json.dumps(dict(read(vpath),utc=read(root/'key.json')['at'])))
        with self.assertRaisesRegex(ValueError, 'out of order'):
            audit.measure(root)
        vpath.write_bytes(previous)
        changed = deepcopy(handoff)
        changed['explanations'][audit.LABELS[0]]['cause'] = 'changed'
        path.write_text(json.dumps(changed))
        with self.assertRaisesRegex(ValueError,'handoff'):
            audit.measure(root)
        path.write_text(json.dumps(handoff))
        (root/'blind'/audit.LABELS[0]/trial.MODULE).write_text('different')
        with self.assertRaisesRegex(ValueError,'blind copy'):
            audit.measure(root)

    def test_inspection_prevents_approval_despite_passing_code(self):
        from tools.diagnosis_score import verdict
        profile = dict(state='COMPLETE', trace={'matches': True}, source='s',
                       diagnosis={'strategy':'fixture'}, progress={'outcome':'PUBLIC_PASS'})
        evidence = dict(utc=timestamp())
        review = dict(reviewer='independent-verifier', label='birch', source_digest='s',
                      diagnosis_digest=digest(profile['diagnosis']), reason='fixture',
                      contract=False, diagnosis=True, utc=timestamp())
        def decision():
            return verdict(review, evidence, profile, 'birch', {'suite': {'case': 'PASS'}})
        self.assertEqual(decision(), 'BLOCKED')
        review.update(contract=True,diagnosis=False)
        self.assertEqual(decision(), 'BLOCKED')
        review['diagnosis'] = True
        profile['trace']['matches'] = False
        self.assertEqual(decision(), 'BLOCKED')
