"""One frozen Gemini Carbon request. No CLI, credential discovery or retry.

The calling operator owns approval, token preflight, prior durable reservation
and the outcome journal. Persist meter(response) independently before attempting
answer(), since incomplete and malformed answers can still incur charges.
"""
import http.client
import json
import os
import signal

from tools.qualify813 import packet
from .assignments813 import public_tasks
from .engineering import require, unique_object
from .reference812 import (HOST, ROUTE, STAGES, MODEL, INPUT, OUTPUT, TIMEOUT,
                           INPUT_PRICE, OUTPUT_PRICE, MAX_STAGE, fingerprint, wire)

_PUBLIC = {t['id']: wire(t) for t in public_tasks()}


def _validate(task, stage):
    require(type(task) is dict and type(task.get('id')) is str and stage in STAGES
            and _PUBLIC.get(task['id']) == wire(task), 'unknown or altered assignment')


def _object(**fields):
    return dict(type='object', properties=fields, required=list(fields), additionalProperties=False)


def build(task, stage):
    """Encode only the public task packet in a new interaction for each stage."""
    _validate(task, stage)
    public = packet(task, stage)
    if stage == 'diagnose':
        integer = dict(type='integer')
        item = (dict(type='array', items=integer)
                if type(task['public']['expected']) is list else integer)
        pair = dict(type='array', items=item, minItems=2, maxItems=2)
        schema = _object(actual=pair, expected=pair, distinguishing=dict(type='string', enum=['A', 'B']),
                         line=dict(type='integer'), cause=dict(type='string'))
    else:
        schema = _object(source=dict(type='string'))
    body = dict(model=MODEL, service_tier='standard', store=False, cache_control={'mode': 'off'},
                input=public['instruction'] + '\n' + wire(public['task']).decode('ascii'),
                response_format=dict(type='text', mime_type='application/json', schema=schema),
                generation_config=dict(max_output_tokens=OUTPUT, thinking_level='medium',
                                       thinking_summaries='none'))
    # Local byte guard only. An independently checked provider token bound is still required.
    require(len(wire(body)) <= INPUT, 'serialized packet exceeds the byte guard')
    return body


def _nonfinite(_):
    raise ValueError('nonfinite number')


def _loads(raw):
    return json.loads(raw, object_pairs_hook=unique_object, parse_constant=_nonfinite)


def post(body):
    """Submit precisely one approved body. The Linux operator must use the main thread."""
    require(type(body) is dict, 'expected a request body')
    data = wire(body)
    require(len(data) <= INPUT and any(data == wire(build(t, s)) for t in public_tasks() for s in STAGES),
            'only frozen public requests may be sent')
    key = os.environ.get('GEMINI_API_KEY', '')
    require(key and key.isascii() and key.isprintable() and not any(c.isspace() for c in key),
            'provider unavailable')

    def expired(*_):
        raise TimeoutError('Gemini request deadline exceeded')

    require(signal.getitimer(signal.ITIMER_REAL) == (0, 0), 'another deadline is active')
    previous = signal.signal(signal.SIGALRM, expired)
    conn = None
    try:
        signal.alarm(TIMEOUT)
        conn = http.client.HTTPSConnection(HOST, timeout=TIMEOUT)
        conn.request('POST', ROUTE, body=data,
                     headers={'Content-Type': 'application/json', 'x-goog-api-key': key})
        response = conn.getresponse()
        require(response.status == 200, 'Gemini request failed')
        raw = response.read(2_000_001)
        require(len(raw) <= 2_000_000, 'response too large')
        return _loads(raw)
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)
        if conn is not None:
            conn.close()


def meter(response):
    """List price in micro-USD before tax, counting thinking and assuming no cache discount."""
    require(type(response) is dict and response.get('model') == MODEL, 'unexpected model')
    usage = response.get('usage')
    require(type(usage) is dict, 'missing usage')
    # Like the reference pilot, accept default-tier omission but reject any conflicting echo.
    require(all(row.get('service_tier', 'standard') == 'standard' for row in (response, usage)),
            'unexpected service tier')
    i, o, t, n = (usage.get(k) for k in ('total_input_tokens', 'total_output_tokens',
                                         'total_thought_tokens', 'total_tokens'))
    cached = usage.get('total_cached_tokens', 0)
    require(all(type(v) is int and v >= 0 for v in (i, o, t, n, cached))
            and cached <= i and 0 < i <= INPUT and o + t <= OUTPUT and i + o + t == n,
            'unreconciled token usage')
    require(not any(usage.get(k) for k in ('total_tool_use_tokens', 'grounding_tool_count',
                                           'tool_use_tokens_by_modality', 'total_media_tokens')),
            'unexpected tool or media charge')
    price = i * INPUT_PRICE + (o + t) * OUTPUT_PRICE
    require(price <= MAX_STAGE, 'charge exceeds reservation')
    return dict(usage=dict(input=i, output=o, thinking=t, cached=cached, total=n),
                list_price_microusd=price)


def answer(task, stage, response):
    """Parse the final text only. Never execute repairs or expose private reasoning steps."""
    billing = meter(response)
    _validate(task, stage)
    require(response.get('status') == 'completed' and billing['usage']['output'] > 0,
            'no completed answer')
    steps = response.get('steps')
    require(type(steps) is list, 'missing response steps')
    pieces = []
    for step in steps:
        require(type(step) is dict, 'invalid response step')
        if step.get('type') == 'thought':
            continue
        require(step.get('type') == 'model_output' and type(step.get('content')) is list
                and step['content'], 'unexpected response step')
        for part in step['content']:
            require(type(part) is dict and part.get('type') == 'text' and type(part.get('text')) is str,
                    'unexpected content')
            pieces.append(part['text'])
    result = _loads(''.join(pieces))
    require(type(result) is dict, 'expected a JSON object')
    if stage == 'repair':
        require(set(result) == {'source'} and type(result['source']) is str and result['source'].strip()
                and len(result['source'].encode()) <= 8192, 'invalid source')
        return result
    require(set(result) == {'actual', 'expected', 'distinguishing', 'line', 'cause'}
            and result['distinguishing'] in ('A', 'B') and type(result['line']) is int
            and 1 <= result['line'] <= len(task['starter'].splitlines())
            and type(result['cause']) is str and result['cause'].strip()
            and len(result['cause']) <= 1800, 'invalid diagnosis')
    for key in ('actual', 'expected'):
        pair = result[key]
        require(type(pair) is list and len(pair) == 2, 'expected both probe predictions')
        for value in pair:
            if type(task['public']['expected']) is list:
                require(type(value) is list and all(type(v) is int for v in value),
                        'expected plain integer lists')
            else:
                require(type(value) is int, 'expected a plain integer')
    return result
