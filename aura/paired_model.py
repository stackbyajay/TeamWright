"""Public, stateless requests for the pinned local manager comparison."""
import json

from . import coaching_model, providers
from .coaching import guided
from .engineering import digest, packet, require, skill
from .paired_budget import LIMITS, charge, preflight

MODEL = 'qwen2.5-coder:7b'
MANIFEST = 'dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364'
RUNTIME = '0.40.26'
SETTINGS = dict(num_ctx=4096, num_thread=4, temperature=0, seed=44)
SYSTEM = ('Implement the function in plain Python without imports. Return JSON mapping the filename '
          'to the complete module string. No Markdown, tests or explanation.')


def _schema():
    step = dict(type='object', required=['do','check'], additionalProperties=False,
                properties={'do':dict(type='string'), 'check':dict(type='integer',enum=[1])})
    return dict(type='object', required=['action','message','steps'], additionalProperties=False,
                properties=dict(action=dict(type='string',enum=['guide']), message=dict(type='string'),
                                steps=dict(type='array',items=step,minItems=2,maxItems=2)))


def public(job):
    """Use just the public assignment, without role, ticket, evidence or initial verdict."""
    data = packet(job,'planning-only')
    filename, = data['files']
    return dict(brief=data['brief'], module=filename, starter=data['files'][filename],
                tests='\n'.join(data['public_tests'].values()))


def _prompt(job, guidance):
    data = public(job)
    if guidance is not None:
        validate_guide(job,guidance)
        data = guided(data,dict(decision=guidance))
    return ('Contract\n'+data['brief'].rstrip()+'\nStarter '+data['module']+'\n'+data['starter']
            +'\nPublic tests\n'+data['tests'])


def validate_guide(job, decision):
    return coaching_model.validate_decision(
        dict(allowed_actions=['guide'],checks=[job['brief']]),decision)


def bound(body):
    """One byte per token is a conservative upper bound on this pinned byte-BPE template."""
    system, user = body['messages']
    require((system['role'],user['role'])==('system','user'), 'unexpected chat template')
    prompt = ('<|im_start|>system\n'+system['content']+'<|im_end|>\n'
              '<|im_start|>user\n'+user['content']+'<|im_end|>\n<|im_start|>assistant\n')
    return len(prompt.encode('utf-8')) + 8


def request(job, arm, role, rows, guidance=None):
    require(arm in LIMITS and role in LIMITS[arm], 'unknown arm or role')
    need_guide = arm=='guided' and role=='engineer'
    require((guidance is not None)==need_guide,'wrong guidance channel')
    tokens, seconds = LIMITS[arm][role]
    profile = dict(kind='ollama', model=MODEL, timeout=seconds, max_tokens=tokens, num_thread=4)
    if role=='manager':
        system, schema = skill('organisation/paired-guide'), _schema()
    else:
        filename, = job['files']
        system = SYSTEM
        schema = dict(type='object', required=[filename], additionalProperties=False,
                      properties={filename:dict(type='string')})
    data = providers._chat_payload(profile,system,_prompt(job,guidance),schema)
    body = json.loads(data)
    body['options'].update(SETTINGS)
    body['keep_alive'] = 0
    preflight(arm,rows,role,bound(body))
    return profile,body


def meter(arm, role, entry, expected, rows, *, limits=LIMITS, expected_model=MODEL):
    """Reject an unexpected endpoint response or missing accounting before decoding any advice."""
    profile,body = expected
    require(entry['name']==role and entry['state']=='RECEIVED' and digest(entry['request'])==digest(body),
            'incomplete call or changed request')
    require(body['model']==profile['model']==expected_model
            and type(body['options']['num_predict']) is int
            and body['options']['num_predict']==profile['max_tokens'], 'request/profile mismatch')
    raw = entry['response']
    require(providers._reported_model(raw,profile,None)==expected_model==profile['model']
            and raw.get('truncated',False) is False, 'model mismatch or truncated prompt')
    used = raw.get('prompt_eval_count')
    cached = raw.get('prompt_eval_cached_count')
    require(type(used) is int and 0 < used <= bound(body) and type(cached) is int and cached==0,
            'bad prompt count or warm context')
    row = dict(role=role, max_output=profile['max_tokens'], timeout_seconds=profile['timeout'],
               input_tokens=used, output_tokens=raw.get('eval_count'), elapsed_seconds=entry['elapsed'])
    charge(arm,rows+[row],complete=False,limits=limits)
    return row
