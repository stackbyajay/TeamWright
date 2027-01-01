"""Predeclared code extraction and independent scoring for the 25-problem local sample."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import math

from . import benchmark, envelopes, exercises51, providers
from .dialogue import read
from .engineering import digest, require

MBPP_SYSTEM = ('Return only the complete Python implementation with the requested name and parameters. '
               'Prefer builtins. Helpers are allowed. The only supported imports are math, heapq, re '
               'and collections with sqrt, gcd, nlargest, findall and Counter. '
               'No markdown, examples, tests or commentary.')


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def plan(profile,model,root):
    items = []
    for name,prompt in exercises51.tasks(root).items():
        task = benchmark._task(profile,benchmark.HUMAN,name,prompt)
        if name.startswith('MBPP/'):
            task['body']['messages'][0]['content'] = MBPP_SYSTEM
        items.append(task)
    return dict(suite=benchmark.CODING,version=exercises51.VERSION,profile=profile,model=model,
                attempts=1,tasks=items,induction=dict(context=benchmark.bench_audio.CONTEXT,
                    question=benchmark.QUESTION,instructions=benchmark.onboarding._INSTRUCTIONS,timeout=120),
                parser=_sha(Path(envelopes.__file__).read_bytes()),
                oracle=_sha(Path(exercises51.__file__).read_bytes()),
                scorer=_sha(Path(__file__).read_bytes()),
                limits=dict(per_task_seconds=300,output_tokens=256))


def _grade(root,row):
    status = row['status']
    result = dict(task=row['task'],seconds=row['seconds'],response=status,
                  envelope=None,verdict=status,reason=status,score=None,
                  generated=None,generation_ns=None,tokens_per_second=None)
    if status!='RETURNED':
        return result
    raw = row['reply']
    count,ns = raw['eval_count'],raw.get('eval_duration')
    result['generated'] = count
    if type(ns) is int and 0<ns<10**15:
        result.update(generation_ns=ns,tokens_per_second=count*1e9/ns)
    if raw['done_reason']!='stop':
        return dict(result,envelope='TRUNCATED',verdict='FAIL',reason='OUTPUT_LIMIT',score=0)
    kind,body = envelopes.split(raw['message']['content'],'python')
    result['envelope'] = kind
    if body is None:
        return dict(result,verdict='FAIL',reason='REFUSED_FORMAT',score=0)
    result['body_sha256'] = _sha(body.encode())
    decision = exercises51.grade(root,row['task'],body)
    verdict = decision['status']
    return dict(result,verdict=verdict,reason=decision['reason'],
                score={'PASS':10,'FAIL':0,'ERROR':None}[verdict])


def _metrics(rows,seconds):
    n = len(rows)
    measured = all(r['tokens_per_second'] is not None for r in rows)
    complete = sum(r['response']=='RETURNED' for r in rows)
    graded = sum(r['score'] is not None for r in rows)
    solved = sum(r['verdict']=='PASS' for r in rows)
    timed = seconds>0 and not any(r['response']=='BLOCKED' for r in rows)
    return dict(planned=n,completed=complete,graded=graded,ungraded=n-graded,solved=solved,
                plain=sum(r['envelope']=='PLAIN' for r in rows),
                fenced=sum(r['envelope']=='FENCED' for r in rows),
                raw_passes=sum(r['envelope']=='PLAIN' and r['verdict']=='PASS' for r in rows),
                fenced_passes=sum(r['envelope']=='FENCED' and r['verdict']=='PASS' for r in rows),
                points=solved*10 if graded else None,possible=n*10,seconds=seconds,
                generated=sum(r['generated'] for r in rows) if measured else None,
                tokens_per_second=(1e9*sum(r['generated'] for r in rows)/
                                   sum(r['generation_ns'] for r in rows)) if measured else None,
                completed_per_minute=60*complete/seconds if timed else None,
                solved_per_minute=60*solved/seconds if timed and graded else None)


def _duration(value):
    return type(value) in (int,float) and math.isfinite(value) and value>=0


def verify(folder,root):
    """Reconcile every reservation before running any candidate in the restricted verifier."""
    lock = read(folder/'lock.json')
    spec = lock['plan']
    config,model = spec['profile'],spec['model']
    key = digest(spec)
    calls = read(folder/'calls.json')
    proof = read(folder/'induction.json')
    approval = read(folder/'approved.json')
    markers = [read(p) for p in sorted(folder.glob('*.start'))]
    require(lock['id']==key==calls['lock']==approval['lock']
            and spec==plan(config,model,root)
            and read(folder/'receipt.json')==dict(lock=key,calls=digest(calls),induction=digest(proof),
                approval=digest(approval),attempts=digest(markers)),
            'coding plan, grading policy, calls or induction changed')
    timeline = [datetime.fromisoformat(t) for t in
                [approval['started'],*[m['at'] for m in markers],calls['ended']]]
    require(all(t.tzinfo is not None for t in timeline) and timeline==sorted(timeline),
            'invalid approval or attempt timing')
    identity = proof['result']['identity']
    require(config['kind']=='ollama' and config['model']==model['name']
            and config['timeout']==300 and config['max_tokens']==256 and proof['model']==model
            and identity['fingerprint']==digest(config) and identity['mode']=='PROVIDER'
            and identity['project_id']==benchmark.PROJECT and identity['employee']==benchmark.MEMBER,
            'unexpected employee, model or limits')
    rows = calls['rows']
    require(len(rows)==len(spec['tasks'])==25,'incomplete coding run')
    starts = set()
    for i,(row,task) in enumerate(zip(rows,spec['tasks'])):
        require(row==read(folder/f'{i:02}.json') and row['task']==task['task']
                and row['status'] in ('BLOCKED','ERROR','TIMEOUT','RETURNED')
                and _duration(row['seconds']),'wrong row, duration or order')
        if row['status']=='BLOCKED':
            require(row['reply'] is None and row['seconds']==0,'blocked task cannot have a result')
            continue
        path = folder/f'{i:02}.start'
        starts.add(path)
        start = read(path)
        require(start['task']==row['task'] and start['lock']==key
                and proof['result']['status']=='PASS' and proof['result']['reason']=='MATCH',
                'missing reservation or admission')
        if row['status']=='RETURNED':
            raw = row['reply']
            providers._reported_model(raw,config,None)
            if raw['done_reason']=='stop':
                providers._content(raw,'ollama')
            require(raw['model']==model['name'] and raw['done'] is True and raw['done_reason'] in ('stop','length')
                    and raw['message']['role']=='assistant' and isinstance(raw['message']['content'],str)
                    and 'tool_calls' not in raw and 'tool_calls' not in raw['message']
                    and type(raw['eval_count']) is int and 0<raw['eval_count']<=256
                    and 0<row['seconds']<300,'completion outside agreed contract')
    require(starts==set(folder.glob('*.start')) and _duration(calls['seconds'])
            and sum(r['seconds'] for r in rows)<=calls['seconds'],'unexpected calls or duration')
    results = [_grade(root,r) for r in rows]
    return dict(suite=spec['suite'],lock=key,record=digest(calls),model=model,
                induction_seconds=proof['seconds'],attempts=len(starts),rows=results,
                overall=_metrics(results,calls['seconds']),
                by_suite={k:_metrics(v,sum(r['seconds'] for r in v))
                          for k,v in [('HumanEval',results[:20]),('MBPP',results[20:])]})


def compare(previous,now):
    require(previous['lock']==now['lock'] and previous['record']!=now['record'],
            'compare different records on an identical model and plan')
    require(all(r['overall']['graded']==25 for r in (previous,now)),'incomplete evaluation')
    change = {}
    for k in ['raw_passes','solved','tokens_per_second','solved_per_minute','seconds']:
        a,b = previous['overall'][k],now['overall'][k]
        change[k] = None if None in (a,b) else b-a
    return dict(lock=now['lock'],change=change,previous=previous['record'],current=now['record'],
                scores={a['task']:b['score']-a['score'] for a,b in zip(previous['rows'],now['rows'])})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--dataset',type=Path,required=True)
    parser.add_argument('--baseline',type=Path)
    args = parser.parse_args()
    score = verify(args.folder,args.dataset)
    if args.baseline:
        score = compare(verify(args.baseline,args.dataset),score)
    print(json.dumps(score,indent=2,allow_nan=False))


if __name__=='__main__':
    main()
