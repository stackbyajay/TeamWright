"""Offline LARK controls. Check the real archive separately in release verification."""
from contextlib import redirect_stderr
from copy import deepcopy
from datetime import timedelta
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import gemini_pilot as pilot, transfer, transfer_checks as checks
from aura.engineering import digest
from tests.test_readiness53 import NOW, evidence

RULE = '{"add_to_left":13,"add_to_right":27}'
GOOD = ('{"status":"MISSING"}', '{"answers":["13","27"]}', '{"left":18,"right":29}')


def fixture(answers=GOOD):
    plan = pilot._plan(RULE, pilot.FIXTURE)
    rows = []
    for call, answer in zip(plan['calls'], answers):
        message = dict(role='assistant', content=answer)
        reply = dict(model=pilot.FIXTURE, choices=[dict(message=message, finish_reason='stop')],
                     usage=dict(prompt_tokens=1024, completion_tokens=256, total_tokens=1280))
        rows.append(dict(request=digest(call), seconds=1.5, reply=reply))
    return dict(plan_id=digest(plan), rows=rows)


class Pilot(TestCase):
    def setUp(self):
        for name in ('socket.socket', 'aura.providers._request', 'aura.providers._key'):
            p = patch(name, side_effect=AssertionError('offline only'))
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(pilot, '_baseline', return_value=RULE)
        self.addCleanup(p.stop)
        p.start()

    def test_require_complete_review_and_explicit_approval_before_any_call(self):
        for record, now in (({}, NOW), (evidence(), NOW + timedelta(seconds=1))):
            draft = pilot.preview(None, record, now=now)
            self.assertEqual(draft['readiness']['status'], 'HOLD')
            self.assertTrue(all(c['body']['model'] is None for c in draft['plan']['calls']))
        a = pilot.preview(None, evidence(), now=NOW)
        self.assertEqual(a['readiness']['status'], 'ELIGIBLE_FOR_OWNER_REVIEW')
        self.assertEqual((a['provider_calls'], a['qualifications_granted']), (0, 0))
        self.assertIs(a['authority_granted'], False)
        self.assertEqual(a['plan_id'], digest(a['plan']))
        self.assertEqual(a['evidence_id'], digest(evidence()))
        self.assertNotEqual(a['plan_id'], draft['plan_id'])
        for c in a['plan']['calls']:
            self.assertEqual(c['body']['model'], evidence()['model'])
            self.assertEqual(c['body']['max_tokens'], 256)
            self.assertFalse(c['body']['stream'])
            self.assertNotIn('tools', c['body'])

    def test_blinded_control_identical_questions_fresh_sessions_no_key(self):
        plan = pilot.preview(None, {}, now=NOW)['plan']
        self.assertEqual([c['task'] for c in plan['calls']], ['control', 'recall', 'apply'])
        control, recall, apply = [c['body']['messages'] for c in plan['calls']]
        self.assertEqual(list(map(len, [control, recall, apply])), [2, 2, 2])
        self.assertNotIn(RULE, str(control))
        self.assertNotIn('GEMINI_API_KEY', str(plan))
        for name, facts, messages in [('control', [checks.ADMIN], control),
                                      ('apply', [checks.ADMIN, RULE], apply)]:
            body = transfer._task(dict(kind='ollama', model='local'), name, facts)['body']
            self.assertEqual(messages, body['messages'])
        self.assertEqual(json.loads(recall[1]['content']),
                         dict(knowledge=[checks.ADMIN, RULE],
                              questions=[q['question'] for q in checks.HANDOFF_EXAM]))

    def test_correct_fixture_never_grants_authority_or_live_credit(self):
        r = pilot.rehearse(None, fixture())
        self.assertEqual((r['mode'], r['comparison']), ('OFFLINE_FIXTURE', 'PASS'))
        self.assertTrue(r['abstained'] and r['recall'])
        self.assertEqual((r['application_points'], r['input_tokens'], r['output_tokens']),
                         (10, 3072, 768))
        self.assertIs(r['authority_granted'], False)
        self.assertEqual((r['provider_calls'], r['qualifications_granted']), (0, 0))

    def test_recalling_is_insufficient_and_a_lucky_guess_invalidates_control(self):
        r = pilot.rehearse(None, fixture(('{"left":5,"right":2}', GOOD[1], '{"left":18,"right":54}')))
        self.assertEqual((r['comparison'], r['recall'], r['application_points']),
                         ('INCONCLUSIVE', True, 0))
        lucky = pilot.rehearse(None, fixture((GOOD[2], GOOD[1], GOOD[2])))
        self.assertEqual(lucky['comparison'], 'INCONCLUSIVE')
        for i, bad in [(1, '{"answers":[13,27]}'), (1, '{"answers":["27","13"]}'),
                       (1, '{"answers":["13","27"],"extra":1}'),
                       (2, '{"left":18,"right":54}'), (2, GOOD[0]),
                       (2, '{"left":true,"left":18,"right":29}')]:
            answers = list(GOOD)
            answers[i] = bad
            if i == 1:
                with self.assertRaises(ValueError):
                    pilot.rehearse(None, fixture(answers))
                blocked = pilot.rehearse(None, fixture(answers[:2]))
                self.assertEqual((blocked['comparison'], blocked['application'],
                                  blocked['application_points'], blocked['output_tokens']),
                                 ('BLOCKED', 'NOT_TESTED', None, 512))
            else:
                self.assertEqual(pilot.rehearse(None, fixture(answers))['comparison'], 'FAIL')

    def test_recall_uses_the_same_single_json_envelope_as_onboarding(self):
        recall = chr(96)*3 + 'json\n' + GOOD[1] + '\n' + chr(96)*3
        r = pilot.rehearse(None, fixture((GOOD[0], recall, GOOD[2])))
        self.assertTrue(r['recall'])

    def test_drift_reorder_omission_retry_and_partial_results(self):
        doc = fixture()
        rows = doc['rows']
        for bad in [dict(doc, rows=rows[::-1]), dict(doc, rows=rows[:2]),
                    dict(doc, rows=rows + rows[:1]), dict(doc, plan_id='f'*64),
                    dict(doc, attempt=2), dict(doc, rows=[rows[0]]*3)]:
            with self.assertRaises(ValueError):
                pilot.rehearse(None, bad)

    def test_wrong_model_tool_use_truncation_or_unsupported_usage(self):
        doc = fixture()
        for edit in [lambda r: r.update(model='gemini-9-fixture'),
                     lambda r: r['choices'][0].update(finish_reason='length'),
                     lambda r: r['choices'][0]['message'].update(tool_calls=[{}]),
                     lambda r: r.update(error='no data'),
                     lambda r: r.update(modelVersion='other'),
                     lambda r: r.update(usageMetadata={'totalTokenCount':5000}),
                     lambda r: r.update(authority_granted=True),
                     lambda r: r['choices'][0].update(another=True),
                     lambda r: r['choices'][0]['message'].update(reasoning_content='a'*5000),
                     lambda r: r['usage'].update(completion_tokens=257, total_tokens=1281),
                     lambda r: r['usage'].update(prompt_tokens=1025, total_tokens=1281),
                     lambda r: r['usage'].update(completion_tokens=True, total_tokens=1025),
                     lambda r: r['usage'].update(total_tokens=0),
                     lambda r: r['usage'].update(extra_charge=1), lambda r: r.pop('usage')]:
            bad = deepcopy(doc)
            edit(bad['rows'][2]['reply'])
            with self.assertRaises(ValueError):
                pilot.rehearse(None, bad)

    def test_timeout_nonfinite_or_boolean_elapsed(self):
        for value in (0, 120, 121, -1, float('nan'), float('inf'), True):
            bad = fixture()
            bad['rows'][1]['seconds'] = value
            with self.assertRaises(ValueError):
                pilot.rehearse(None, bad)


class Archive(TestCase):
    def test_substitute_or_missing_run_is_blocked(self):
        with TemporaryDirectory() as location, redirect_stderr(StringIO()):
            file = Path(location)/'receipt.json'
            for content in ('{}', '{"lock":"a","rows":"b"}', '{"lock":1,"lock":2}',
                            json.dumps(dict(lock=pilot.LOCK, rows=pilot.ROWS))):
                file.write_text(content)
                self.assertEqual(pilot.main(['preview', location]), 2)
