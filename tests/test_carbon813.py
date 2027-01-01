"""Offline transport doubles and synthetic usage only. No API credentials required."""
import json
import os
import signal
from unittest import TestCase
from unittest.mock import patch

from aura import carbon813 as c
from aura.assignments813 import public_tasks
from tools.qualify813 import packet


TASKS = {task['id']: task for task in public_tasks()}
SCALAR, VECTOR = TASKS['state-02'], TASKS['audio-01']
DIAG = dict(actual=[0, 1], expected=[2, 3], line=1, cause='Synthetic cause.', distinguishing='B')
REPAIR = dict(source='synthetic text, never executed')


def response(content=DIAG):
    text = content if isinstance(content, str) else json.dumps(content)
    return dict(model=c.MODEL, status='completed', service_tier='standard',
                usage=dict(total_input_tokens=1090, total_output_tokens=111,
                           total_thought_tokens=1549, total_tokens=2750, total_cached_tokens=0),
                steps=[dict(type='thought', content='not part of the returned text'),
                       dict(type='model_output', content=[dict(type='text', text=text[:12]),
                                                         dict(type='text', text=text[12:])])])


class Packets(TestCase):
    def test_all_frozen_public_packets_and_schemas(self):
        seen = set()
        for task in TASKS.values():
            for stage in ('diagnose', 'repair'):
                with self.subTest(task=task['id'], stage=stage):
                    body = c.build(task, stage)
                    seen.add(c.fingerprint(body))
                    self.assertLessEqual(len(c.wire(body)), 4096)
                    expected = packet(task, stage)
                    self.assertEqual(body['input'], expected['instruction'] + '\n'
                                     + c.wire(expected['task']).decode('ascii'))
                    self.assertEqual(set(body), {'model', 'service_tier', 'input', 'cache_control',
                                                 'generation_config', 'store', 'response_format'})
                    self.assertEqual(body['model'], 'gemini-4-carbon')
                    self.assertIs(body['store'], False)
                    self.assertEqual(body['cache_control'], {'mode':'off'})
                    self.assertEqual(body['service_tier'], 'standard')
                    self.assertEqual(body['generation_config'], dict(max_output_tokens=8192,
                                     thinking_level='medium', thinking_summaries='none'))
                    fmt = body['response_format']
                    self.assertEqual((fmt['type'], fmt['mime_type']), ('text','application/json'))
                    schema = fmt['schema']
                    self.assertIs(schema['additionalProperties'], False)
                    self.assertEqual(set(schema['properties']), set(schema['required']))
                    if stage == 'repair':
                        self.assertEqual(schema['properties'], {'source':{'type':'string'}})
                        for label in ('probes', 'rival', 'cause'):
                            self.assertNotIn(label, expected['task'])
                    else:
                        props = schema['properties']
                        self.assertEqual(set(props), set(DIAG))
                        for key in ('actual', 'expected'):
                            pair = props[key]
                            self.assertEqual((pair['minItems'], pair['maxItems']), (2,2))
                            item = (dict(type='array',items=dict(type='integer'))
                                    if isinstance(task['public'][key],list) else dict(type='integer'))
                            self.assertEqual(pair['items'],item)
        self.assertEqual(len(seen),40)

    def test_altered_tasks_are_rejected(self):
        for task in (dict(SCALAR, answer='private'),dict(SCALAR, id='unapproved'),
                     dict(SCALAR, contract='changed')):
            with self.assertRaises(ValueError):
                c.build(task, 'repair')
        with self.assertRaises(ValueError):
            c.build(SCALAR, 'unknown')


class Accounting(TestCase):
    def test_pilot_arithmetic_and_maximum(self):
        r = response()
        self.assertEqual(c.meter(r), dict(list_price_microusd=37560,
                         usage=dict(input=1090, output=111, thinking=1549, cached=0,total=2750)))
        r['usage'].update(total_cached_tokens=1090)
        self.assertEqual(c.meter(r)['list_price_microusd'],37560)
        r['usage'].update(total_input_tokens=4096,total_output_tokens=192,
                          total_thought_tokens=8000,total_tokens=12288)
        self.assertEqual(c.meter(r)['list_price_microusd'],180224)

    def test_wrong_model_tier_unreconciled_or_additional_usage(self):
        for fields in [dict(model='other'),dict(service_tier='priority'),dict(usage=None)]:
            with self.assertRaises(ValueError):
                c.meter(dict(response(), **fields))
        for change in (dict(total_input_tokens=0,total_tokens=1660),
                       dict(total_input_tokens=4097,total_tokens=5757),
                       dict(total_output_tokens=8192,total_tokens=10831),
                       dict(total_thought_tokens=-1,total_tokens=1200),
                       dict(total_thought_tokens=True,total_tokens=1202),
                       dict(total_cached_tokens=1091),dict(total_cached_tokens=False),
                       dict(total_tokens=2751),dict(total_tool_use_tokens=1),
                       dict(service_tier='priority'),dict(grounding_tool_count=[{}]),
                       dict(total_media_tokens=1),dict(tool_use_tokens_by_modality=['media'])):
            r = response()
            r['usage'].update(change)
            with self.subTest(change=change),self.assertRaises(ValueError):
                c.meter(r)
        for name in ('total_input_tokens', 'total_output_tokens', 'total_thought_tokens','total_tokens'):
            r = response()
            del r['usage'][name]
            with self.assertRaises(ValueError):
                c.meter(r)

    def test_incomplete_and_invalid_answers_remain_billable(self):
        for r in [response('bad JSON'),dict(response(),status='incomplete'),
                  dict(response(),steps=[]),dict(response(),steps=[dict(type='tool_call')])]:
            self.assertEqual(c.meter(r)['list_price_microusd'], 37560)
            with self.assertRaises(ValueError):
                c.answer(SCALAR,'diagnose',r)
        r = response()
        r['usage'].update(total_output_tokens=0,total_tokens=2639)
        self.assertEqual(c.meter(r)['list_price_microusd'],35340)
        with self.assertRaises(ValueError):
            c.answer(SCALAR,'diagnose',r)


class ParseOnly(TestCase):
    def test_plain_integer_list_and_source(self):
        self.assertEqual(c.answer(SCALAR,'diagnose',response()),DIAG)
        v = dict(DIAG, actual=[[],[5,-1]], expected=[[3,2],[]])
        self.assertEqual(c.answer(VECTOR,'diagnose',response(v)),v)
        self.assertEqual(c.answer(VECTOR,'repair',response(REPAIR)),REPAIR)
        with self.assertRaises(ValueError):
            c.answer(SCALAR,'diagnose',response(v))
        with self.assertRaises(ValueError):
            c.answer(VECTOR,'diagnose',response(dict(v,expected=[[False],[]])))

    def test_reject_wrong_fields_types_and_schema(self):
        for changes in (dict(actual=[1]),dict(expected=[True,2]),dict(actual=[1,2.0]),
                        dict(line=True),dict(line=0),dict(line=100),dict(cause=' '),
                        dict(distinguishing='C'),dict(source='leak')):
            with self.subTest(changes=changes),self.assertRaises(ValueError):
                c.answer(SCALAR,'diagnose',response(dict(DIAG,**changes)))
        for raw in ('{"source":"x","source":"y"}','{"source":NaN}',dict(source=' '),
                    dict(source='é'*4097), DIAG, dict(REPAIR,notes='other')):
            with self.assertRaises(ValueError):
                c.answer(VECTOR,'repair',response(raw))

    def test_meter_checked_before_parse(self):
        with self.assertRaisesRegex(ValueError,'missing usage'):
            c.answer(SCALAR,'diagnose',dict(response('{'),usage=None))


class MockTransport(TestCase):
    def setUp(self):
        self.body = c.build(SCALAR,'diagnose')
        self.https = self.enterContext(patch.object(c.http.client,'HTTPSConnection'))
        self.enterContext(patch.dict(os.environ, {'GEMINI_API_KEY':'synthetic-key'}, clear=True))
        self.res = self.https.return_value.getresponse.return_value
        self.res.status = 200
        self.res.read.return_value = c.wire(response())

    def test_single_post_without_history_or_credentials_in_body(self):
        self.assertEqual(c.post(self.body),response())
        self.https.assert_called_once_with('generativelanguage.googleapis.com',timeout=600)
        conn = self.https.return_value
        conn.request.assert_called_once_with('POST','/v1beta/interactions',body=c.wire(self.body),
            headers={'Content-Type':'application/json','x-goog-api-key':'synthetic-key'})
        self.assertNotIn(b'synthetic-key', c.wire(self.body))
        self.res.read.assert_called_once_with(2_000_001)
        conn.close.assert_called_once()

    def test_modified_request_and_missing_key_never_reach_transport(self):
        for changes in (dict(input='unapproved'),dict(store=True),dict(tools=[]),
                        dict(model='other'),dict(service_tier='priority'),
                        dict(previous_interaction_id='old')):
            with self.assertRaises(ValueError):
                c.post(dict(self.body,**changes))
        del os.environ['GEMINI_API_KEY']
        with self.assertRaises(ValueError):
            c.post(self.body)
        self.https.assert_not_called()

    def test_no_redirect_or_retry(self):
        for code in (302,429,500):
            self.res.status = code
            with self.assertRaises(ValueError):
                c.post(self.body)
            self.https.return_value.request.assert_called_once()
            self.https.return_value.close.assert_called_once()
            self.https.reset_mock()

    def test_timeout_and_alarm_restoration(self):
        previous = signal.getsignal(signal.SIGALRM)
        self.https.return_value.getresponse.side_effect = TimeoutError
        with self.assertRaises(TimeoutError):
            c.post(self.body)
        self.https.return_value.request.assert_called_once()
        self.https.return_value.close.assert_called_once()
        self.assertEqual(signal.getsignal(signal.SIGALRM), previous)
        self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0,0))

    def test_reject_oversized_or_ambiguous_reply(self):
        for raw in (b' ' * 2_000_001,b'{"usage":null,"usage":{}}',b'{"a":NaN}'):
            self.res.read.return_value = raw
            with self.assertRaises(ValueError):
                c.post(self.body)
            self.https.return_value.request.assert_called_once()
            self.https.reset_mock()
