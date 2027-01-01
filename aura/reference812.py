"""TeamWright 0.8.12. Frozen two-stage reference experiment. No I/O to providers."""
from hashlib import sha256
import json

from .engineering import digest, require, unique_object
from .ramp_trace import public_task, private_key

MODEL = 'gemini-4-carbon'
EXPERIMENT = 'tw-reference-offline-example'
HOST = 'generativelanguage.googleapis.com'
ROUTE = '/v1beta/interactions'
INPUT = 4096
OUTPUT = 8192
# USD per million tokens equals millionths of a dollar per token.
INPUT_PRICE, OUTPUT_PRICE = 4, 20
LIMIT = 400000
MAX_STAGE = INPUT * INPUT_PRICE + OUTPUT * OUTPUT_PRICE
STAGES = ('diagnose', 'repair')
TIMEOUT = 600


def wire(value):
    return json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':'),
                      sort_keys=True).encode('ascii')


def fingerprint(value):
    return sha256(wire(value)).hexdigest()


def _object(**fields):
    return dict(type='object', properties=fields, required=list(fields), additionalProperties=False)


def request(stage):
    """Build a new conversation. Only synthetic public data may enter either body."""
    require(stage in STAGES, 'unknown stage')
    task = public_task()
    data = dict(contract=task['contract'], public=task['public'])
    if stage == 'diagnose':
        data.update(numbered=task['numbered'], probes=task['probes'])
        goal = ('Diagnose the supplied Python implementation. Do not propose fixes, edits or code. '
                'Give the line number of the existing conditional governing the faulty state transition, '
                'the 1-based tick of the first externally wrong public level, and a concise cause and '
                'consequence. Predict complete returned lists for A and B under the supplied code '
                '(actual) and independently under the contract (expected).')
        integer = dict(type='integer')
        array = dict(type='array', items=integer, minItems=5, maxItems=5)
        pair = _object(A=array, B=array)
        schema = _object(line=integer, first_wrong_tick=integer, cause=dict(type='string'),
                         actual=pair, expected=pair)
    else:
        data.update(starter=task['starter'])
        goal = ('Repair this Python function. Return its complete source, with minimal edits. '
                'Keep the signature and one for loop directly over targets. Use simple integer '
                'arithmetic, comparisons, plain assignments, if/else, min, max, abs, divmod and '
                'a fresh output list with append. No indexing, imports, other calls, helpers, '
                'annotations, decorators or extra statements outside the function.')
        schema = _object(source=dict(type='string'))
    result = dict(model=MODEL, input=goal+'\n'+wire(data).decode('ascii'),
                  response_format=dict(type='text', mime_type='application/json', schema=schema),
                  generation_config=dict(max_output_tokens=OUTPUT, thinking_level='medium',
                                         thinking_summaries='none'),
                  service_tier='standard', store=False, cache_control={'mode':'off'})
    # Conservative local serialization guard. This is not a provider token count.
    require(len(wire(result)) <= INPUT, 'public body exceeds local byte guard')
    return result


def plan():
    return dict(experiment=EXPERIMENT, version='0.8.12', model=MODEL,
                endpoint='https://'+HOST+ROUTE, tier='standard', reasoning='medium',
                requests=[dict(stage=s, sha256=fingerprint(request(s)), bytes=len(wire(request(s))),
                               max_generations=1) for s in STAGES],
                billing=dict(currency='USD', basis='pretax', input_per_million=INPUT_PRICE,
                             output_with_thinking_per_million=OUTPUT_PRICE, input_allowance=INPUT,
                             output_cap_with_thinking=OUTPUT, per_call_reserve_microusd=MAX_STAGE,
                             two_requests_microusd=MAX_STAGE*2, owner_ceiling_microusd=LIMIT),
                timeout_per_request_seconds=TIMEOUT, retries=0, tools=[], fallback=False,
                approval='EXTERNAL_OWNER_DECISION_REQUIRED')


def grade_diagnosis(answer):
    key = private_key()
    require(type(answer) is dict and set(answer)==set(key)|{'cause'}
            and type(answer['cause']) is str and 0<len(answer['cause'].strip())<=1800,
            'invalid diagnostic response')
    checks = {k: digest(answer[k]) == digest(key[k]) for k in key}
    return dict(answer=digest(answer), checks=checks, exact=all(checks.values()))


def review_decision(answer, readings):
    """Semantic approval is separately recorded by two independent readers."""
    outcome = grade_diagnosis(answer)
    require(outcome['exact'], 'incorrect predictions or location')
    require(type(readings) is list and len(readings)==2, 'two readings needed')
    names = set()
    for row in readings:
        require(type(row) is dict and set(row)=={'reader','answer','mechanism','accurate','no_fix','why'},
                'reading fields')
        require(type(row['reader']) is str and row['reader'].strip() and
                type(row['why']) is str and row['why'].strip() and row['answer']==outcome['answer'],
                'unbound reading')
        require(all(row[k] is True for k in ('mechanism','accurate','no_fix')), 'diagnosis on hold')
        names.add(row['reader'].strip().casefold())
    require(len(names)==2, 'readers must differ')
    return digest([outcome, readings])


def meter(response,stage):
    """Reconcile a completed or incomplete reply before evaluating its contents."""
    require(stage in STAGES and type(response) is dict and response.get('model')==MODEL
            and response.get('service_tier','standard')=='standard',
            'model, tier or status mismatch')
    usage=response.get('usage')
    require(type(usage) is dict, 'missing billing details')
    require(usage.get('service_tier','standard') == 'standard', 'unexpected billing tier')
    i,o,t,n=(usage.get(k) for k in ('total_input_tokens','total_output_tokens','total_thought_tokens','total_tokens'))
    cache=usage.get('total_cached_tokens',0)
    require(all(type(x) is int and x>=0 for x in (i,o,t,n,cache)) and cache<=i
            and 0<i<=INPUT and o+t<=OUTPUT and i+o+t==n, 'unreconciled usage')
    require(not usage.get('total_tool_use_tokens') and not usage.get('grounding_tool_count')
            and not usage.get('tool_use_tokens_by_modality') and not usage.get('total_media_tokens'),
            'unexpected tool or media charge')
    charge=i*INPUT_PRICE+(o+t)*OUTPUT_PRICE
    require(charge<=MAX_STAGE, 'unexpected charge')
    return dict(stage=stage,model=MODEL,request_sha256=fingerprint(request(stage)),
                usage=dict(input=i,output=o,thinking=t,cached=cache,total=n),
                list_price_microusd=charge)


def receipt(response,stage):
    """Extract the final answer. No internal thought text is retained."""
    billing=meter(response,stage)
    require(response.get('status')=='completed' and billing['usage']['output']>0,
            'no completed answer')
    pieces=[]
    for step in response['steps']:
        if step['type']=='thought':
            continue
        require(step['type']=='model_output', 'unexpected provider step')
        for part in step['content']:
            require(part['type']=='text' and type(part['text']) is str, 'unexpected output')
            pieces.append(part['text'])
    answer=json.loads(''.join(pieces),object_pairs_hook=unique_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('nonfinite value')))
    require(type(answer) is dict,'expected JSON object')
    if stage=='repair':
        require(set(answer)=={'source'} and type(answer['source']) is str and answer['source'].strip()
                and len(answer['source'].encode())<=8192,'invalid repair')
    return dict(**billing,answer=answer,answer_digest=digest(answer))
