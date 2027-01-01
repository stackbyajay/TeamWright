"""Test the locked comparison transports with simulated HTTP only."""
from copy import deepcopy
import http.client
import json
import os
from unittest import TestCase
from unittest.mock import patch

from aura import transport57 as t


PROMPT = 'Return JSON with two Python helpers. π'
KEY = 'muse-fixture-invalid-secret'
LOCAL = dict(model='qwen2.5-coder:3b', done=True, done_reason='stop',
             message=dict(role='assistant', content='{"x":"value"}'),
             prompt_eval_count=45, prompt_eval_cached_count=12, eval_count=9)
PAID = dict(modelVersion='gemini-3.5-flash-lite', candidates=[
    dict(content=dict(role='model', parts=[dict(text='{"x":'), dict(text='"value"}')]),
         finishReason='STOP')],
    usageMetadata=dict(promptTokenCount=45, candidatesTokenCount=9, thoughtsTokenCount=5,
                       cachedContentTokenCount=12, totalTokenCount=59, serviceTier='standard'))


class Transport(TestCase):
    def setUp(self):
        self.http = self.enterContext(patch.object(http.client, 'HTTPConnection'))
        self.https = self.enterContext(patch.object(http.client, 'HTTPSConnection'))
        self.enterContext(patch.dict(os.environ, {'GEMINI_API_KEY':KEY}, clear=True))

    def reply(self, factory, data, status=200, extra=0):
        response = factory.return_value.getresponse.return_value.__enter__.return_value
        response.status = status
        body = data if type(data) is bytes else json.dumps(data).encode()
        response.read.return_value = body
        response.length = len(body) + extra
        return response

    def paid(self, **kwargs):
        return t.request('gemini', PROMPT, 14, 10, activation=t.MUSE_ACK, **kwargs)

    def test_one_user_turn_and_explicit_mode(self):
        a = t.payload('ollama', PROMPT, 14)
        b = t.payload('gemini', PROMPT, 14)
        self.assertEqual(a['messages'], [dict(role='user', content=PROMPT)])
        self.assertEqual(b['contents'], [dict(role='user', parts=[dict(text=PROMPT)])])
        self.assertEqual(a['options'], dict(num_ctx=4096, num_predict=14, num_thread=4,
                                             seed=57, temperature=0))
        self.assertEqual(a['format'], 'json')
        self.assertIs(a['stream'], False)
        self.assertEqual(b['generationConfig'], dict(maxOutputTokens=14, temperature=0,
            responseMimeType='application/json', thinkingConfig={'thinkingLevel':'MINIMAL'}))
        self.assertEqual(b['serviceTier'], 'standard')
        for body in [a, b]:
            self.assertNotIn('tools', body)
            self.assertNotIn(KEY, json.dumps(body))
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_local_request_never_reads_key_or_uses_proxy(self):
        self.reply(self.http, LOCAL)
        with patch.object(os.environ, 'get', side_effect=AssertionError('no env lookup')):
            row = t.request('ollama', PROMPT, 14, 1.5)
        self.https.assert_not_called()
        self.http.assert_called_once_with('127.0.0.1', 11555, timeout=1.5)
        conn = self.http.return_value
        conn.request.assert_called_once()
        method, path, body, headers = conn.request.call_args.args
        self.assertEqual((method, path), ('POST','/api/chat'))
        self.assertEqual(headers, {'Content-Type':'application/json'})
        self.assertEqual(json.loads(body), t.payload('ollama', PROMPT, 14))
        self.assertEqual(row, dict(input=45, output=9, thinking=0, model=t.OLLAMA_MODEL,
                                  text='{"x":"value"}', raw=LOCAL))
        self.assertEqual(t.parse('ollama', row['raw']), row)
        conn.close.assert_called_once()

    def test_paid_interlock_before_lookup_or_connection(self):
        with patch.object(os.environ,'get',side_effect=AssertionError('premature lookup')):
            for ack in (None, False, True, 'yes', t.MUSE_ACK.lower()):
                with self.assertRaisesRegex(t.Stop, 'MUSE_CONFIRMATION_REQUIRED'):
                    t.request('gemini', PROMPT, 14, 10, activation=ack)
            with self.assertRaisesRegex(t.Stop, 'UNEXPECTED_ACTIVATION'):
                t.request('ollama', PROMPT, 14, 10, activation=t.MUSE_ACK)
        del os.environ['GEMINI_API_KEY']
        with self.assertRaisesRegex(t.Stop, 'GEMINI_KEY_REQUIRED'):
            self.paid()
        for key in ('', 'bad key', 'bad\nkey'):
            os.environ['GEMINI_API_KEY'] = key
            with self.assertRaisesRegex(t.Stop, 'GEMINI_KEY_REQUIRED'):
                self.paid()
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_muse_charges_thinking_and_cached_prompt_in_full(self):
        self.reply(self.https, PAID)
        row = self.paid()
        self.assertEqual(row, dict(input=45, output=14, thinking=5, model=t.GEMINI_MODEL,
                                   text='{"x":"value"}', raw=PAID))
        self.assertEqual(t.parse('gemini', row['raw']), row)
        self.https.assert_called_once_with('generativelanguage.googleapis.com', timeout=10)
        conn = self.https.return_value
        conn.set_debuglevel.assert_called_once_with(0)
        conn.request.assert_called_once()
        method, path, body, headers = conn.request.call_args.args
        self.assertEqual((method, path), ('POST','/v1beta/models/gemini-3.5-flash-lite:generateContent'))
        self.assertEqual(json.loads(body), t.payload('gemini', PROMPT, 14))
        self.assertEqual(headers['x-goog-api-key'], KEY)
        self.assertNotIn(KEY, str((method, path, body, row)))
        conn.close.assert_called_once()
        self.http.assert_not_called()

    def test_equal_caps_and_conservative_input_reservation(self):
        self.assertEqual(t.reserve('π'), 130)
        for mode in ('gemini', 'ollama'):
            t.payload(mode, 'x'*1920, 2048)
            with self.assertRaisesRegex(t.Stop, 'CONTEXT_LIMIT'):
                t.payload(mode, 'x'*1921, 2048)
        for args in [('other',PROMPT,9,30),('ollama','',9,30),('ollama','\ud800',9,30),
                     ('ollama',PROMPT,-1,30),('ollama',PROMPT,2049,30),('ollama',PROMPT,True,30),
                     ('gemini',PROMPT,1,False),('gemini',PROMPT,1,901),
                     ('gemini',PROMPT,10,float('nan')),('gemini',PROMPT,10,float('inf'))]:
            with self.assertRaises(t.Stop):
                t.request(*args)
        self.http.assert_not_called()
        self.https.assert_not_called()

    def test_remote_failure_is_terminal_no_redirect_or_retry_or_response_leak(self):
        for n, code in enumerate((301,307,401,403,429,500,503),1):
            response = self.reply(self.https, {'error':KEY}, code)
            with self.assertRaises(t.Stop) as failure:
                self.paid()
            self.assertEqual(failure.exception.reason, f'HTTP_{code}')
            self.assertEqual(self.https.return_value.request.call_count, n)
            self.assertEqual(self.https.return_value.close.call_count, n)
            response.read.assert_not_called()
        self.http.assert_not_called()

    def test_timeout_and_transport_failures_do_not_expose_message(self):
        for exc, why in [(TimeoutError(KEY),'TIMEOUT'),(OSError(KEY),'TRANSPORT'),
                         (http.client.HTTPException(KEY),'TRANSPORT')]:
            self.https.return_value.request.side_effect = exc
            with self.assertRaises(t.Stop) as failure:
                self.paid()
            self.assertEqual(str(failure.exception), why)
        self.assertEqual(self.https.return_value.close.call_count, 3)
        self.https.return_value.request.side_effect = None
        self.reply(self.https, PAID)
        with patch.object(t.time, 'monotonic', side_effect=[1.0,11.001]):
            with self.assertRaisesRegex(t.Stop, 'TIMEOUT'):
                self.paid()

    def test_invalid_response_size_duplicates_utf8_and_invalid_usage(self):
        for data,extra in [(b'{"x":1,"x":2}',0),(b'\xff',0),(PAID,1),
                           (b' '*1_048_577,0),(dict(PAID,error=KEY),0)]:
            self.reply(self.https, data, extra=extra)
            with self.assertRaises(t.Stop) as failure:
                self.paid()
            self.assertNotIn(KEY,str(failure.exception))
        for field in ('promptTokenCount','candidatesTokenCount','totalTokenCount',
                      'thoughtsTokenCount','cachedContentTokenCount','toolUsePromptTokenCount'):
            for n in (-1,True,1.5,'2',None):
                raw = deepcopy(PAID)
                raw['usageMetadata'][field] = n
                with self.assertRaisesRegex(t.Stop,'INVALID_METER'):
                    t.parse('gemini', raw)
        for field in ('prompt_eval_count','eval_count','prompt_eval_cached_count'):
            for n in (False,None,-1,1.0,'2'):
                with self.assertRaisesRegex(t.Stop,'INVALID_METER'):
                    t.parse('ollama',dict(LOCAL, **{field:n}))

    def test_reject_missing_use_underreported_thinking_and_other_services(self):
        for edits in ({'totalTokenCount':54},{'toolUsePromptTokenCount':2},
                      {'cachedContentTokenCount':46},{'serviceTier':'priority'}):
            raw = dict(PAID,usageMetadata=dict(PAID['usageMetadata'], **edits))
            with self.assertRaises(t.Stop):
                t.parse('gemini',raw)
        usage = PAID['usageMetadata'].copy()
        del usage['thoughtsTokenCount']
        with self.assertRaises(t.Stop):
            t.parse('gemini',dict(PAID,usageMetadata=usage))
        usage['totalTokenCount'] = 54
        self.assertEqual(t.parse('gemini',dict(PAID,usageMetadata=usage))['thinking'],0)
        with self.assertRaises(t.Stop):
            t.parse('ollama',dict(LOCAL,prompt_eval_cached_count=46))

    def test_unexpected_identity_or_nontext_answers_stop_collection(self):
        cand = PAID['candidates'][0]
        for edits in [dict(finishReason='SAFETY'), dict(content=dict(role='user', parts=[])),
                      dict(content=dict(role='model',parts=[{'text':'a','functionCall':{}}])),
                      dict(content=dict(role='model',parts=[{'text':'a','thought':True}]))]:
            with self.assertRaises(t.Stop):
                t.parse('gemini',dict(PAID,candidates=[dict(cand,**edits)]))
        for edits in [dict(error='provider'),dict(modelVersion='other'),
                      dict(candidates=[cand,cand]),dict(promptFeedback=dict(blockReason='OTHER'))]:
            with self.assertRaises(t.Stop):
                t.parse('gemini',dict(PAID,**edits))
        for edits in [dict(model='other'),dict(remote_host='cloud'),dict(truncated=True),
                      dict(done=False),dict(done_reason='error'),
                      dict(message=dict(LOCAL['message'],tool_calls=[]))]:
            with self.assertRaises(t.Stop):
                t.parse('ollama',dict(LOCAL,**edits))

    def test_truncated_attempts_preserve_evidence_and_receive_no_answer(self):
        g = deepcopy(PAID)
        g['candidates'][0]['finishReason']='MAX_TOKENS'
        for mode, raw in [('gemini',g),('ollama',dict(LOCAL,done_reason='length'))]:
            row = t.parse(mode,raw)
            self.assertEqual(row['text'],'')
            self.assertEqual(row['raw'],raw)
            self.assertGreater(row['output'],0)
        g['candidates'][0].pop('content')
        g['usageMetadata'].pop('candidatesTokenCount')
        g['usageMetadata']['totalTokenCount']=50
        self.assertEqual(t.parse('gemini',g)['output'],5)

    def test_reject_overage_and_credential_echo_before_return(self):
        raw = deepcopy(PAID)
        raw['usageMetadata'].update(thoughtsTokenCount=6, totalTokenCount=60)
        self.reply(self.https, raw)
        with self.assertRaisesRegex(t.Stop, 'RESERVATION_EXCEEDED'):
            self.paid()
        self.reply(self.http, dict(LOCAL,prompt_eval_count=t.reserve(PROMPT)+1))
        with self.assertRaisesRegex(t.Stop, 'RESERVATION_EXCEEDED'):
            t.request('ollama', PROMPT, 14, 10)
        for raw in [dict(PAID,responseId=KEY),dict(PAID,responseId='x'+KEY+'y')]:
            self.reply(self.https,raw)
            with self.assertRaises(t.Stop) as failure:
                self.paid()
            self.assertNotIn(KEY,str(failure.exception))
