"""One engineer, one optional repair. No verifier evidence in the model channel."""
import ast
import json

from . import paired_budget as budget, paired_model as model, providers
from .engineering import digest, inspect_proposal, require, same_inventory, skill
from .patch_policy import eligibility

ARM = 'feedback'
LIMITS = {ARM: {'draft': (352, 280), 'repair': (416, 320)}}
DRAFT = 'Write concise Python under 290 tokens. No imports. Return JSON with complete source only.'


def counts(record):
    require(all(type(record[k]) is int and record[k] >= 0 for k in ('ran','failures','errors'))
            and record['ran']==len(record['ids'])>0, 'invalid counts')
    ids = record['ids'] + record['subtests']
    for key, count in [('failed_ids','failures'), ('error_ids','errors')]:
        require(len(record[key])==record[count] and all(i in ids for i in record[key]),
                'inconsistent test events')
    status = 'ERROR' if record['errors'] else 'FAIL' if record['failures'] else 'PASS'
    require(record['status']==status, 'inconsistent verdict')


def checked(result, files, tests, baseline, *, public=False):
    """Keep deterministic evidence only. A runner error is never a candidate failure."""
    require(result.get('source') == digest(files) and result.get('suite') == digest(tests)
            and baseline['suite'] == digest(tests), 'wrong source or tests')
    require(all(type(result.get(k)) is int and result[k]==0
                for k in ('runner_exit','expected','unexpected','skipped'))
            and same_inventory(result, baseline)
            and result.get('ran') == baseline['ran'] > 0, 'incomplete execution')
    counts(result)
    record = {k:result[k] for k in ('status','ran','source','suite','ids','subtests',
                                    'failures','failed_ids','errors','error_ids')}
    if public:
        notes = result['observations']
        require(sorted(n['test'] for n in notes) == sorted(result['error_ids']+result['failed_ids']),
                'missing diagnostic evidence')
        record['observations'] = notes
    return record


def _examples(tests):
    # Supply actual public assertions, avoiding the test framework boilerplate.
    cases = {}
    for filename, code in tests.items():
        for cls in ast.parse(code).body:
            if isinstance(cls, ast.ClassDef):
                for fn in cls.body:
                    if isinstance(fn, ast.FunctionDef) and fn.name.startswith('test'):
                        key = '.'.join((filename[:-3], cls.name, fn.name))
                        cases[key] = '\n'.join(ast.unparse(node) for node in fn.body)
    require(cases, 'need named public examples')
    return cases


def failures(job, prior, evidence):
    counts(evidence)
    require(evidence['status'] in ('FAIL','ERROR') and evidence['source'] == digest(prior)
            and evidence['suite'] == digest(job['public']), 'need a public failure for this draft')
    cases = _examples(job['public'])
    require(sorted(cases)==evidence['ids'], 'wrong public methods')
    ids = [*evidence['failed_ids'], *evidence['error_ids']]
    notes = evidence['observations']
    require(ids and sorted(ids) == sorted(n['test'] for n in notes), 'incomplete observations')
    lines = []
    for item in notes:
        key = item['test'].split(' ')[0]
        require(key in cases, 'unknown public example')
        suffix = item['test'][len(key):]
        lines.append(cases[key] + suffix + ' -> ' + item['kind'] + ': ' + item['detail'])
    return lines


def _body(stage, system, user):
    tokens, seconds = LIMITS[ARM][stage]
    profile = dict(kind='ollama', model=model.MODEL, timeout=seconds, max_tokens=tokens, num_thread=4)
    fields = ('source',) if stage == 'draft' else ('cause', 'source')
    schema = dict(type='object', additionalProperties=False, required=list(fields),
                  properties={k:dict(type='string') for k in fields})
    body = json.loads(providers._chat_payload(profile, system, user, schema))
    body['options'].update(model.SETTINGS)
    body['keep_alive'] = 0
    return profile, body


def limits(profile):
    tokens = profile['max_tokens']
    maximum, seconds = LIMITS[ARM]['repair']
    require(type(tokens) is int and 0 < tokens <= maximum, 'invalid repair allocation')
    return {ARM: {**LIMITS[ARM], 'repair': (tokens, seconds)}}


def request(job, stage, rows, prior=None, evidence=None):
    public = model.public(job)
    prompt = public['brief'].rstrip() + '\n'
    if stage == 'draft':
        require(not rows and prior is None and evidence is None, 'draft must start fresh')
        user = prompt + public['starter'] + '\n'.join(_examples(job['public']).values())
        pair = _body(stage, DRAFT, user)
        budget.preflight(ARM, rows, stage, model.bound(pair[1]), limits=LIMITS)
        return pair
    require(stage == 'repair' and prior and evidence and list(prior)==[public['module']],
            'expected draft and public measurements')
    failed = failures(job, prior, evidence)
    measured = budget.charge(ARM, rows, complete=False, limits=LIMITS)
    remaining = budget.COMBINED_TOKENS - measured['combined_tokens']
    # Preserve the complete source and at least one witnessed failure. Shrink
    # the diagnostic list before reducing output. Never borrow from another job.
    for count in range(len(failed), 0, -1):
        user = prompt + prior[public['module']] + '\nFailed:\n' + '\n'.join(failed[:count])
        profile, body = _body(stage, skill('engineering/public-feedback').strip(), user)
        reserve = remaining - model.bound(body)
        if reserve >= profile['max_tokens']:
            break
    require(reserve > 0, 'insufficient room for repair request')
    cap = min(profile['max_tokens'], reserve)
    profile['max_tokens'] = body['options']['num_predict'] = cap
    budget.preflight(ARM, rows, stage, model.bound(body), limits=limits(profile))
    return profile, body


def profile_matches(profile, tokens, seconds):
    return digest(profile) == digest(dict(kind='ollama',model=model.MODEL,timeout=seconds,
                                          max_tokens=tokens,num_thread=4))


def interpret(job, stage, pair, call, rows, prior):
    """Account before decoding. Never silently turn a missing receipt into spare budget."""
    require(call['name']==stage and digest(call['request'])==digest(pair[1]), 'wrong request')
    if call['state'] in ('TIMEOUT', 'REQUEST_FAILED', 'NOT_STARTED'):
        return dict(state=call['state'])
    require(call['state']=='RECEIVED', 'unknown call state')
    try:
        plan = LIMITS if stage=='draft' else limits(pair[0])
        allowed, seconds = budget.preflight(ARM, rows, stage, model.bound(pair[1]), limits=plan)
        options = pair[1]['options']
        require(type(options['num_predict']) is int and options['num_predict']==allowed
                and profile_matches(pair[0], allowed, seconds), 'invalid call allocation')
        row = model.meter(ARM, stage, call, pair, rows, limits=plan)
    except (KeyError, TypeError, ValueError, AttributeError):
        return dict(state='UNVERIFIED_METER')
    rows.append(row)
    try:
        raw = call['response']
        require(raw.get('done_reason')=='stop', 'missing normal completion')
        reply = providers._decode(providers._content(raw, 'ollama'))
        fields = {'source'} if stage=='draft' else {'source','cause'}
        require(isinstance(reply,dict) and set(reply)==fields, 'invalid fields')
        cause = reply.get('cause')
        require(stage=='draft' or isinstance(cause,str), 'invalid diagnosis')
        name, = job['files']
        files = {name:reply['source']}
        subject = inspect_proposal(job, stage, dict(ticket=stage, files=files))
        if prior:
            require(eligibility(prior, files)=='REVIEW', 'no functional repair')
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, OverflowError):
        return dict(state='INVALID_REPLY')
    return dict(state='INSPECTION', subject=subject, files=files, cause=cause)
