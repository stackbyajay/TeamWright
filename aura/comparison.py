"""Frozen 0.5.5 three-arm Ollama trial. Collection and offline grading are separate."""
import argparse
from datetime import datetime
import hashlib
import http.client
import json
import math
import secrets
from pathlib import Path
import time

from . import benchmark, comparison_cases as cases, comparison_grade as verifier
from . import comparison_route as routing, paired_model, providers
from .benchmark import write
from .dialogue import read, timestamp
from .engineering import digest, require
from .worker import deadline


ARMS = ('solo', 'fixed', 'dynamic')
IDENTITY = dict(name=routing.MODEL, ollama='0.40.26', quantization='Q4_K_M',
                digest='f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225')
LIMITS = dict(combined=8192, output=768, seconds=900)
PROFILE = dict(kind='ollama', model=routing.MODEL, endpoint=routing.ENDPOINT, num_thread=4,
               timeout=300, max_tokens=256)
SYSTEM = ('Write Python. Return a JSON object mapping each requested name to its complete '
          'source string. One def per key with exact function name and positional arity. '
          'No Markdown, imports, decorators, globals, defaults or variadic arguments. '
          'Prefer unannotated Python with standard builtins. The final function must use '
          'both helpers together for at least one valid input with nonempty results. ')


def _body(public, role, names, tokens):
    schema = dict(type='object', properties={k:dict(type='string') for k in names},
                  required=names, additionalProperties=False)
    question = public + '\nImplement only: ' + ', '.join(names)
    cfg = dict(PROFILE, max_tokens=tokens)
    payload = providers._chat_payload(cfg, SYSTEM + routing.BRIEFS[role], question, schema)
    body = providers._decode(payload)
    body['options'].update(seed=55, num_ctx=4096)
    body['keep_alive'] = 0
    return body


def _arm(key, case, arm):
    public = case['title'] + '\n' + '\n'.join(p['spec'] for p in case['parts'])
    routing_case = {k:case[k] for k in ('title','parts')}
    assignment = routing.route(routing_case, arm)
    functions = [p['name'] for p in case['parts']]
    groups = [functions] if arm == 'solo' else [[fn] for fn in functions]
    seconds, tokens = (LIMITS[k] // len(groups) for k in ('seconds','output'))
    calls = []
    for names in groups:
        role = assignment['assignments'][names[0]]
        body = _body(public, role, names, tokens)
        bound = paired_model.bound(body)
        require(bound + tokens <= body['options']['num_ctx'], 'prompt could exceed context')
        calls.append(dict(role=role, names=names, seconds=seconds, tokens=tokens,
                          input_bound=bound, body=body))
    require(sum(c['input_bound'] + c['tokens'] for c in calls) <= LIMITS['combined']
            and sum(c['seconds'] for c in calls) == LIMITS['seconds']
            and sum(c['tokens'] for c in calls) == LIMITS['output'], 'unequal arm budgets')
    return dict(case=key, arm=arm, public=digest(public), assignment=assignment, calls=calls)


def plan():
    """Rotate order, freeze all requests and the independent verifier before any inference."""
    rounds = []
    for i, (key, case) in enumerate(cases.CASES.items()):
        rounds.extend(_arm(key, case, arm) for arm in ARMS[i:] + ARMS[:i])
    require(len(rounds) == 9 and rounds[1]['calls'] == rounds[2]['calls'],
            'expected three assignments with an identical paired control first')
    files = ('comparison','comparison_route','comparison_cases','comparison_grade','human_eval',
             'allocate','routing','paired_model','providers','benchmark','worker')
    code = {name:hashlib.sha256(Path(__file__).with_name(name + '.py').read_bytes()).hexdigest()
            for name in files}
    return dict(protocol='three-arm-055', model=IDENTITY, profile=PROFILE, limits=LIMITS,
                code=code, oracle=digest(cases.CASES), rounds=rounds, retries=0, hosted=False)


def prepare(folder):
    """A new nonce and original path distinguish approvals of the same benchmark."""
    spec = dict(plan(), trial_id=secrets.token_hex(16),
                location=digest(str(folder.resolve())))
    return benchmark.lock(folder, spec)


def _resident():
    target = providers._settings(PROFILE)
    conn = http.client.HTTPConnection(target.hostname, target.port, timeout=5)
    try:
        conn.request('GET','/api/ps')
        response = conn.getresponse()
        require(response.status==200, 'could not check resident models')
        return providers._decode(response.read(1000000))['models']
    finally:
        conn.close()


def _cold():
    # keep_alive=0 unloads asynchronously. Wait without spending an inference request.
    for _ in range(60):
        models = _resident()
        if models == []:
            return
        require([(m['name'],m['digest']) for m in models] ==
                [(IDENTITY['name'],IDENTITY['digest'])], 'shared inference server')
        time.sleep(0.5)
    raise ValueError('previous model still loaded')


def _identity():
    require(benchmark._server(PROFILE) == IDENTITY, 'wrong local model or runtime')


def _check(folder, approval, *, live=False):
    lock = read(folder/'lock.json')
    saved = lock['plan']
    if live:
        require(saved['location']==digest(str(folder.resolve())), 'use original approved directory')
    require(isinstance(saved['trial_id'], str) and len(saved['trial_id'])==32
            and all(c in '0123456789abcdef' for c in saved['trial_id']), 'invalid trial ID')
    frozen = dict(plan(), trial_id=saved['trial_id'], location=saved['location'])
    require(approval == lock['id'] == digest(frozen) and digest(lock['plan']) == approval,
            'approval, requests, source or checks changed')
    return frozen


def _meter(call, reply):
    require(isinstance(reply, dict) and
            providers._reported_model(reply, PROFILE, None) == routing.MODEL and
            reply.get('truncated',False) is False and reply.get('done') is True and
            reply.get('done_reason') in ('stop','length') and 'tool_calls' not in reply,
            'invalid or incomplete model receipt')
    message = reply.get('message')
    require(isinstance(message,dict) and message.get('role') == 'assistant'
            and isinstance(message.get('content'),str) and 'tool_calls' not in message
            and not message.get('thinking'), 'unexpected message')
    n, m = reply.get('prompt_eval_count'), reply.get('eval_count')
    cached = reply.get('prompt_eval_cached_count')
    require(type(n) is int and 0 < n <= call['input_bound'] and type(cached) is int and cached == 0
            and type(m) is int and 0 < m <= call['tokens'], 'invalid usage or cached prompt')
    return n, m


def _invoke(call):
    cfg = dict(PROFILE, timeout=call['seconds'], max_tokens=call['tokens'])
    then = time.monotonic()
    reply, status = None, 'ERROR'
    try:
        with deadline(call['seconds']):
            reply = providers._decode(providers._request(
                providers._settings(cfg), cfg, None, json.dumps(call['body']).encode()))
            _meter(call, reply)
            status = 'RECEIVED'
    except (providers.ProviderTimeout, TimeoutError):
        status = 'TIMEOUT'
    except (ValueError, OSError, TypeError, KeyError, http.client.HTTPException):
        pass
    seconds = time.monotonic() - then
    if seconds > call['seconds']:
        status = 'TIMEOUT'
    return dict(status=status, seconds=seconds, reply=reply)


def _sequence(spec):
    for trial in spec['rounds']:
        for call in trial['calls']:
            yield trial, call


def _ticket(key, i, trial, call):
    return dict(lock=key, index=i, case=trial['case'], arm=trial['arm'], call=digest(call))


def run(folder, approval, answer):
    """New, exclusive run. Refuse to resume a partially consumed agreement."""
    require(answer == 'yes', 'explicit confirmation required')
    spec = _check(folder, approval, live=True)
    require({p.name for p in folder.iterdir()} == {'lock.json'}, 'expected an unused plan')
    _identity()
    signoff = dict(lock=approval, started=timestamp(), mode='LOCAL_OLLAMA', answer=answer)
    write(folder/'approved.json', signoff)
    chain = digest(signoff)
    for i, (trial, call) in enumerate(_sequence(spec)):
        _cold()
        _identity()
        _check(folder, approval, live=True)
        require(read(folder/'approved.json') == signoff, 'signoff changed during collection')
        start = _ticket(approval, i, trial, call)
        write(folder/f'{i:02}.start', start)
        row = dict(ticket=start, previous=chain, **_invoke(call))
        write(folder/f'{i:02}.json', row)
        _identity()
        chain = digest(row)
        print(i+1, trial['case'], trial['arm'], call['role'], row['status'],
              round(row['seconds'],2), flush=True)
    write(folder/'receipt.json', dict(lock=approval, chain=chain, ended=timestamp()))


def _read_calls(folder, spec, key):
    """Check every reservation and every receipt, including failures, before grading."""
    approved = read(folder/'approved.json')
    require(approved['lock'] == key and approved['mode'] == 'LOCAL_OLLAMA'
            and approved['answer']=='yes', 'missing signoff')
    chain = digest(approved)
    expected = {'lock.json','approved.json','receipt.json'}
    rows = []
    for i, (trial, call) in enumerate(_sequence(spec)):
        expected.update({f'{i:02}.start', f'{i:02}.json'})
        start = read(folder/f'{i:02}.start')
        row = read(folder/f'{i:02}.json')
        require(digest(row['ticket']) == digest(start) == digest(_ticket(key, i, trial, call))
                and row['previous'] == chain, 'missing or mismatched attempt')
        chain = digest(row)
        elapsed = row['seconds']
        require(type(elapsed) in (float,int) and math.isfinite(elapsed) and elapsed > 0
                and row['status'] in ('ERROR','TIMEOUT','RECEIVED'), 'invalid receipt')
        if row['status'] == 'RECEIVED':
            require(elapsed <= call['seconds'], 'call exceeded its deadline')
            _meter(call,row['reply'])
        rows.append(row)
    receipt = read(folder/'receipt.json')
    started, ended = (datetime.fromisoformat(t) for t in (approved['started'], receipt['ended']))
    require(started.tzinfo and ended.tzinfo and started <= ended, 'invalid trial chronology')
    require(receipt['lock'] == key and receipt['chain'] == chain and
            {p.name for p in folder.iterdir()} == expected, 'unexpected or incomplete evidence')
    return rows


def _answer(call, row):
    if row['status'] != 'RECEIVED':
        return {}, row['status']
    raw = row['reply']
    if raw['done_reason'] != 'stop':
        return {}, 'TRUNCATED'
    try:
        sources = providers._decode(raw['message']['content'])
        require(set(sources) == set(call['names']) and all(
            isinstance(s,str) and s.strip() and len(s.encode()) <= 16384 for s in sources.values()),
            'wrong source inventory')
    except (ValueError, RecursionError):
        return {}, 'MALFORMED'
    return sources, 'OK'


def _score(trial, rows):
    sources, outcomes = {}, []
    inputs = outputs = 0
    for call, row in zip(trial['calls'], rows, strict=True):
        if row['status'] == 'RECEIVED':
            n, m = _meter(call, row['reply'])
            inputs += n
            outputs += m
        found, kind = _answer(call, row)
        outcomes.append(kind)
        sources.update(found)
    elapsed = sum(row['seconds'] for row in rows)
    require(inputs+outputs <= LIMITS['combined'] and outputs <= LIMITS['output'], 'over budget')
    measured = all(row['status']=='RECEIVED' for row in rows)
    if measured:
        require(elapsed <= LIMITS['seconds'], 'over time budget')
    result = verifier.grade(cases.CASES[trial['case']], sources)
    valid = measured and result['status'] != 'ERROR'
    ns = [r['reply'].get('eval_duration') for r in rows] if measured else []
    generation_ns = sum(ns) if ns and all(type(v) is int and 0 < v <= 10**15 for v in ns) else None
    return dict(case=trial['case'], arm=trial['arm'], generation_ns=generation_ns,
                owners=trial['assignment']['assignments'],
                calls=len(rows), responses=outcomes, seconds=elapsed, valid=valid,
                inputs=inputs if measured else None, outputs=outputs if measured else None,
                rating=round(10*result['passed']/result['total'],2) if valid else None,
                grade=result, answer_id=digest(sources))


def _summary(arm, results):
    rows = [r for r in results if r['arm']==arm]
    valid = all(r['valid'] for r in rows)
    solved = sum(r['grade']['status']=='PASS' for r in rows)
    elapsed = sum(r['seconds'] for r in rows)
    generation = [r['generation_ns'] for r in rows]
    speed = (sum(r['outputs'] for r in rows) * 1e9 / sum(generation)
             if valid and all(generation) else None)
    return dict(tokens_per_second=speed, valid=valid, planned=len(rows), solved=solved if valid else None,
                passed=sum(r['grade']['passed'] for r in rows) if valid else None,
                total=sum(r['grade']['total'] for r in rows), seconds=elapsed,
                calls=sum(r['calls'] for r in rows),
                input_tokens=sum(r['inputs'] for r in rows) if valid else None,
                output_tokens=sum(r['outputs'] for r in rows) if valid else None,
                solved_per_request_minute=60*solved/elapsed if valid else None)


def verify(folder):
    key = read(folder/'lock.json')['id']
    frozen = _check(folder,key)
    rows = iter(_read_calls(folder, frozen, key))
    results = [_score(t, [next(rows) for _ in t['calls']]) for t in frozen['rounds']]
    controls = results[1:3]
    comparable = all(r['valid'] and set(r['responses']) == {'OK'} for r in controls)
    return dict(lock=key, protocol=frozen['protocol'],
                status='COMPLETE' if all(r['valid'] for r in results) else 'INCONCLUSIVE',
                control_same_sources=(results[1]['answer_id']==results[2]['answer_id']
                                      if comparable else None),
                arms={a:_summary(a,results) for a in ARMS}, results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('plan','run','verify'):
        cmd = modes.add_parser(mode)
        cmd.add_argument('folder',type=Path)
        if mode=='run':
            cmd.add_argument('--approve', required=True)
            cmd.add_argument('--answer', required=True, choices=['yes'])
    args = parser.parse_args()
    if args.mode=='plan':
        print(prepare(args.folder))
    elif args.mode=='run':
        run(args.folder, args.approve, args.answer)
    else:
        result = verify(args.folder)
        print(json.dumps(result, indent=2,allow_nan=False))
        if result['status']!='COMPLETE':
            raise SystemExit(1)


if __name__ == '__main__':
    main()
