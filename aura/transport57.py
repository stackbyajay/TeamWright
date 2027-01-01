"""One direct request for the approved 0.5.7 comparison. No model discovery.

The coordinator owns approval, cumulative reservations and the process wall
timer. The Muse acknowledgement is a second, explicit operator interlock on
the paid transport, not proof of identity or permission to start a study.
Offline request construction and replay do not need environment variables.
"""
import http.client
import json
import os
import time

from . import providers

OLLAMA_MODEL = 'qwen2.5-coder:3b'
GEMINI_MODEL = 'gemini-3.5-flash-lite'
MUSE_ACK = 'MUSE_ONLY_CONFIRMED_STANDARD_GEMINI_057'
CONTEXT = 4096
_MAX_BYTES = 1_048_576


class Stop(RuntimeError):
    """A terminal condition. The message contains no provider-supplied text."""

    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


def _check(ok, reason='INVALID_RESPONSE'):
    if not ok:
        raise Stop(reason)


def reserve(prompt):
    """Conservative per-message UTF-8 estimate including chat framing.

    This is not a hosted tokenizer guarantee. Reconcile the provider's actual
    count on every reply, including all cached input, before another request.
    """
    _check(type(prompt) is str and prompt.strip(), 'INVALID_PROMPT')
    try:
        return len(prompt.encode('utf-8')) + 128
    except UnicodeError:
        raise Stop('INVALID_PROMPT') from None


def payload(mode, prompt, max_output):
    """Produce the exact non-streaming JSON request body without credentials."""
    _check(mode in ('ollama', 'gemini'), 'UNKNOWN_MODE')
    _check(type(max_output) is int and 0 < max_output <= 2048, 'OUTPUT_LIMIT')
    _check(reserve(prompt) + max_output <= CONTEXT, 'CONTEXT_LIMIT')
    if mode == 'ollama':
        return dict(model=OLLAMA_MODEL, messages=[dict(role='user', content=prompt)],
                    options=dict(temperature=0, num_predict=max_output, seed=57,
                                 num_ctx=CONTEXT, num_thread=4),
                    stream=False, format='json', keep_alive='5m')
    return dict(contents=[dict(role='user', parts=[dict(text=prompt)])],
                generationConfig=dict(temperature=0, maxOutputTokens=max_output,
                                      responseMimeType='application/json',
                                      thinkingConfig=dict(thinkingLevel='MINIMAL')),
                serviceTier='standard')


def _tokens(value, *, zero=False):
    _check(type(value) is int and value >= (0 if zero else 1), 'INVALID_METER')
    return value


def _ollama(raw):
    _check(raw.get('model') == OLLAMA_MODEL and
           not (raw.get('remote_host') or raw.get('remote_model')), 'WRONG_MODEL')
    _check(raw.get('done') is True and raw.get('done_reason') in ('stop', 'length')
           and raw.get('truncated', False) is False, 'INCOMPLETE')
    msg = raw.get('message')
    _check(type(msg) is dict and msg.get('role') == 'assistant'
           and not msg.get('thinking') and not msg.get('refusal')
           and 'tool_calls' not in msg and 'function_call' not in msg
           and 'tool_calls' not in raw)
    inputs = _tokens(raw.get('prompt_eval_count'))
    cached = _tokens(raw.get('prompt_eval_cached_count'), zero=True)
    _check(cached <= inputs, 'INVALID_METER')
    return msg.get('content'), inputs, _tokens(raw.get('eval_count')), 0, OLLAMA_MODEL


def _gemini(raw):
    _check(raw.get('modelVersion') == GEMINI_MODEL, 'WRONG_MODEL')
    feedback = raw.get('promptFeedback', {})
    _check(type(feedback) is dict and not feedback.get('blockReason'), 'PROMPT_BLOCKED')
    candidates = raw.get('candidates')
    _check(type(candidates) is list and len(candidates) == 1 and type(candidates[0]) is dict)
    only = candidates[0]
    _check(only.get('finishReason') in ('STOP', 'MAX_TOKENS'), 'INCOMPLETE')
    truncated = only['finishReason'] == 'MAX_TOKENS'
    msg = only.get('content', {})
    _check(type(msg) is dict and (msg.get('role') == 'model' or (truncated and not msg)))
    parts = msg.get('parts', [])
    _check(type(parts) is list and (parts or truncated) and all(
        type(p) is dict and p.keys() <= {'text', 'thought', 'thoughtSignature'}
        and p.get('thought', False) is False and type(p.get('text')) is str
        for p in parts))
    usage = raw.get('usageMetadata')
    _check(type(usage) is dict, 'INVALID_METER')
    _check(usage.get('serviceTier', 'standard') in
           ('standard', 'STANDARD', 'unspecified', 'SERVICE_TIER_UNSPECIFIED'), 'WRONG_TIER')
    inputs = _tokens(usage.get('promptTokenCount'))
    visible = _tokens(usage.get('candidatesTokenCount', 0), zero=truncated and not parts)
    thinking = _tokens(usage.get('thoughtsTokenCount', 0), zero=True)
    _check(visible + thinking > 0
           and _tokens(usage.get('cachedContentTokenCount', 0), zero=True) <= inputs
           and _tokens(usage.get('toolUsePromptTokenCount', 0), zero=True) == 0
           and _tokens(usage.get('totalTokenCount')) == inputs + visible + thinking,
           'INVALID_METER')
    return ''.join(p['text'] for p in parts), inputs, visible + thinking, thinking, GEMINI_MODEL


def parse(mode, raw):
    """Recompute a receipt from a decoded response, leaving answer grading separate."""
    _check(mode in ('ollama', 'gemini'), 'UNKNOWN_MODE')
    _check(type(raw) is dict and 'error' not in raw, 'PROVIDER_ERROR')
    text, ins, outs, thinking, model = (_ollama if mode == 'ollama' else _gemini)(raw)
    truncated = (raw['done_reason'] == 'length' if mode == 'ollama'
                 else raw['candidates'][0]['finishReason'] == 'MAX_TOKENS')
    _check(type(text) is str and (text.strip() or truncated))
    _check(ins + outs <= CONTEXT and outs <= 2048, 'INVALID_METER')
    try:
        _check(len(json.dumps(raw, ensure_ascii=False, allow_nan=False).encode()) <= _MAX_BYTES)
    except (ValueError, TypeError, RecursionError):
        raise Stop('INVALID_RESPONSE') from None
    return dict(text='' if truncated else text, input=ins, output=outs,
                thinking=thinking, model=model, raw=raw)


def _post(mode, body, seconds, key):
    headers = {'Content-Type': 'application/json'}
    if mode == 'ollama':
        conn = http.client.HTTPConnection('127.0.0.1', 11555, timeout=seconds)
        path = '/api/chat'
    else:
        conn = http.client.HTTPSConnection('generativelanguage.googleapis.com', timeout=seconds)
        path = f'/v1beta/models/{GEMINI_MODEL}:generateContent'
        headers['x-goog-api-key'] = key
    try:
        conn.set_debuglevel(0)
        conn.request('POST', path, json.dumps(body, allow_nan=False).encode(), headers)
        with conn.getresponse() as response:
            if response.status != 200:
                raise Stop(f'HTTP_{response.status}')
            expected = response.length
            data = response.read(_MAX_BYTES + 1)
            _check(len(data) <= _MAX_BYTES and (expected is None or len(data) == expected),
                   'INVALID_RESPONSE_SIZE')
            return providers._decode(data)
    finally:
        conn.close()


def request(mode, prompt, max_output, seconds, *, activation=None):
    """Send at most one POST. Socket timeouts cannot cancel an in-flight remote job."""
    _check(type(seconds) in (int, float) and 0 < seconds <= 900, 'TIME_LIMIT')
    body = payload(mode, prompt, max_output)
    key = None
    if mode == 'gemini':
        _check(type(activation) is str and activation == MUSE_ACK, 'MUSE_CONFIRMATION_REQUIRED')
        key = os.environ.get('GEMINI_API_KEY')
        _check(key and key.isascii() and key.isprintable() and ' ' not in key,
               'GEMINI_KEY_REQUIRED')
        _check(key not in prompt, 'INVALID_PROMPT')
    else:
        _check(activation is None, 'UNEXPECTED_ACTIVATION')
    start = time.monotonic()
    try:
        raw = _post(mode, body, seconds, key)
        if key:
            _check(key not in json.dumps(raw, ensure_ascii=False, allow_nan=False),
                   'INVALID_RESPONSE')
        result = parse(mode, raw)
        _check(not key or key not in result['text'])
    except TimeoutError:
        raise Stop('TIMEOUT') from None
    except (http.client.HTTPException, OSError, OverflowError):
        raise Stop('TRANSPORT') from None
    except (TypeError, ValueError, RecursionError):
        raise Stop('INVALID_RESPONSE') from None
    _check(time.monotonic() - start <= seconds, 'TIMEOUT')
    _check(result['input'] <= reserve(prompt) and result['output'] <= max_output,
           'RESERVATION_EXCEEDED')
    return result
