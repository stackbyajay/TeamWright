"""Synthetic Ollama responses. No sockets, service or model required."""
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from aura import ollama_stream as stream

MODEL = 'fixture:local'
REQUEST = dict(model=MODEL, stream=True, think=True, messages=[],
               options=dict(num_predict=40, num_ctx=128))
BODY = json.dumps(REQUEST).encode()
ANSWER = dict(line=4, cause='Sample explanation.', actual=[1, -2], expected=[0, 4], distinguishes='A')


def frame(text='', done=False, **fields):
    item = dict(model=MODEL, done=done, message=dict(role='assistant', content=text))
    if done:
        item.update(done_reason='stop', prompt_eval_count=80, eval_count=32)
    return (json.dumps(item | fields) + '\n').encode()


class LocalChat(unittest.TestCase):
    def setUp(self):
        self.client = self.enterContext(patch('aura.ollama_stream.http.client.HTTPConnection'))
        self.connection = self.client.return_value

    def response(self, data, status=200):
        response = BytesIO(data)
        response.status = status
        self.connection.getresponse.return_value = response
        return stream.frames(11556, BODY)

    def test_stream_and_meter(self):
        progress = frame(message=dict(role='assistant', thinking='discarded'))
        end = frame('done', True, prompt_eval_cached_count=20)
        it = self.response(b'\n' + frame() + progress + frame('half') + frame(' ') + end)
        self.client.assert_not_called()
        self.assertEqual(next(it), dict(content='', thought=True, done=False, reason=None, usage=None))
        self.assertEqual(next(it), dict(content='half', thought=False, done=False, reason=None, usage=None))
        self.assertEqual(list(it), [dict(content=' done', thought=False, done=True, reason='stop',
                                        usage=dict(prompt=80, cached=20, generated=32))])
        self.client.assert_called_once_with('127.0.0.1', 11556, timeout=430)
        self.connection.request.assert_called_once_with('POST', '/api/chat', BODY,
                                                       {'Content-Type': 'application/json'})
        self.connection.close.assert_called_once()

    def test_empty_noise_does_not_count_as_progress(self):
        blank = frame(message=dict(role='assistant', thinking=' \n'))
        self.assertEqual(len(list(self.response(blank + frame() + frame('answer', True)))), 1)
        for raw in (b'', blank, frame('answer'), frame('', True), frame(' ', True)):
            with self.assertRaises(ValueError):
                list(self.response(raw))

    def test_truncated_without_public_answer(self):
        end, = self.response(frame('', True, done_reason='length', eval_count=40))
        self.assertEqual(end['reason'], 'length')
        self.assertEqual(end['usage'], dict(prompt=80, cached=0, generated=40))

    def test_cancel_and_error_close_once(self):
        it = self.response(frame('a') + frame('b', True))
        next(it)
        it.close()
        self.connection.close.assert_called_once()
        self.connection.reset_mock()
        self.connection.getresponse.side_effect = TimeoutError('private server details')
        with self.assertRaisesRegex(ValueError, '^local chat transport interrupted$'):
            list(stream.frames(11556, BODY))
        self.connection.request.assert_called_once()
        self.connection.close.assert_called_once()

    def test_no_redirect_or_retry(self):
        for status in (301, 307, 404, 500):
            with self.assertRaises(ValueError):
                list(self.response(frame('fake', True), status))
        self.assertEqual(self.connection.request.call_count, 4)

    def test_request_validation_precedes_connection(self):
        for port in [False, 0, 65536, 1.5]:
            with self.assertRaises(ValueError):
                list(stream.frames(port, BODY))
        for change in [dict(stream=1), dict(model='fake:cloud'), dict(remote_model='other'), dict(tools=[]),
                       dict(options={}), dict(options=dict(num_predict=True)),
                       dict(options=dict(num_predict=20, num_ctx=19))]:
            with self.assertRaises(ValueError):
                list(stream.frames(1, json.dumps(REQUEST | change).encode()))
        for body in [bytearray(BODY), b'[]', b'{"x":1,"x":1}']:
            with self.assertRaises(ValueError):
                list(stream.frames(1, body))
        self.client.assert_not_called()

    def test_malformed_stream(self):
        end = frame('done', True)
        for malformed in [b'[]\n', b'{"x":1,"x":2}\n', b'\xff\n', b'broken\n',
                          frame('a' * 65536), frame('x', error='message'), frame(model='other'),
                          frame(remote_host=''), frame(remote_model='remote'),
                          frame(message=dict(role='system')), frame(message=dict(role='assistant', content=7)),
                          frame(message=dict(role='assistant', thinking=False)),
                          frame(message=dict(role='assistant', tool_calls=[])),
                          frame(eval_count=12), frame(done_reason='stop'), frame(done=1)]:
            with self.assertRaises(ValueError):
                list(self.response(malformed + end))
        with self.assertRaises(ValueError):
            next(self.response(end + end))
        with patch.object(stream, '_MAX_STREAM', len(end)), self.assertRaises(ValueError):
            list(self.response(frame('a') + end))

    def test_final_accounting(self):
        for change in [dict(prompt_eval_count=0), dict(prompt_eval_count=True),
                       dict(prompt_eval_count=99), dict(prompt_eval_cached_count=81),
                       dict(prompt_eval_cached_count=False), dict(prompt_eval_cached_count=-1),
                       dict(eval_count=0), dict(eval_count=41), dict(eval_count=1.5),
                       dict(done_reason=None), dict(done_reason='load')]:
            with self.assertRaises(ValueError):
                list(self.response(frame('answer', True, **change)))

    def test_public_answer_shape(self):
        self.assertEqual(stream.validate_answer(BODY, json.dumps(ANSWER)), ANSWER)
        for change in [dict(actual=[1, True]), dict(expected=[0]), dict(line=True), dict(cause=' '),
                       dict(cause=None), dict(expected=[1, 2.0]), dict(distinguishes='C'), dict(extra=1)]:
            with self.assertRaises(ValueError):
                stream.validate_answer(BODY, json.dumps(ANSWER | change))
        for invalid in ['{}', '[]', 'not json', '{"x":1,"x":2}', b'{}']:
            with self.assertRaises(ValueError):
                stream.validate_answer(BODY, invalid)
        self.client.assert_not_called()
