"""Counterbalanced PCM trial. Only the explicit collect() API can request inference."""
from pathlib import Path
import time

from aura import handoff68 as t, period_rule67, providers, allocate, worker
from aura.engineering import digest,require
from tools import trace66 as earlier
from tools.trace66 import read,write,sha,panel,meter_for

PLAN='260b1e45c61569f601a0947c05deb0828e3dec82619599bb2ab8f29d5af3bd2a'
PLAN_SHA='81a10374c2e905f44db5ca432a4f4cbb8078480e18335ea947d0e3d86a05f790'
ORACLE='346587570d2e7dbcfb576a39ac58132edba7e652f3a529914eeddf7ca5c74bba'


def oracle(home):
    path=home.parent/'validation/independent/answers.json'
    require(sha(path)==ORACLE,'independent answers changed')
    return read(path)


def frozen(home):
    helpers=earlier.plan_from_prior(home)['helpers']
    p=home/'plan.json'
    plan=read(p)
    require(sha(p)==PLAN_SHA and digest(plan)==PLAN==digest(t.make_plan(helpers)),
            'wrong trial, sources or budget')
    require(digest(oracle(home))==digest({k:t.truth(k,v) for k,v in plan['cases'].items()}),
            'independent diagnosis mismatch')
    return plan


def permit(home):
    return digest(dict(home=str(home.resolve()),plan=PLAN,oracle=ORACLE,
                       collector=sha(Path(__file__)),formatter=sha(Path(t.__file__)),
                       calculator=sha(Path(period_rule67.__file__)),shared=sha(Path(earlier.__file__)),
                       extra=[sha(Path(m.__file__)) for m in (t.trace67,t.trace66,providers,allocate,worker)],
                       live='one shared diagnosis per pair of repairs'))


def recorded(home,lane,stage,answer=None):
    return verify_record(home,lane,stage,answer,frozen(home),PLAN,t)


def verify_record(home,lane,stage,answer,plan,PLAN,t):
    req,raw,meter=panel(home,lane,stage)
    info,mark=read(req),read(meter)
    want=dict(lane=lane,stage=stage,profile=plan['profile'],plan=PLAN,
              handoff=digest(answer) if answer is not None else None,
              request=providers._decode(t.payload(plan,lane,answer)),started_ns=info['started_ns'])
    require(type(info['started_ns']) is int and info['started_ns']>0 and
            digest(info)==digest(want) and sha(req)==mark['request_sha256'] and
            (sha(raw) if raw.is_file() else None)==mark['reply_sha256'],'record changed')
    require(type(mark['elapsed_seconds']) in (int,float) and mark['elapsed_seconds']>=0,
            'invalid elapsed time')
    if not raw.is_file() or 'error' in mark:
        require(mark['status'] in ('TIMEOUT','INCOMPLETE'),'missing response')
        return mark['status'],None
    reply=read(raw)
    usage=meter_for(reply)
    if mark['elapsed_seconds']>=300:
        usage['status']='TIMEOUT'
    require(digest(usage)==digest({k:mark[k] for k in usage}),'usage mismatch')
    if mark['status']!='OK':
        return mark['status'],None
    try:
        return 'OK',providers._decode(providers._content(reply,'ollama'))
    except (KeyError,TypeError,ValueError,RecursionError):
        return 'INVALID_FORMAT',None


def diagnose(home,lane):
    status,raw=recorded(home,lane,'diagnosis')
    if status!='OK':
        return dict(status=status)
    plan=frozen(home)
    try:
        outcome=t.decide(plan,lane,raw)
    except (ValueError,TypeError,RecursionError):
        return dict(status='INVALID_FORMAT',raw=raw)
    exact=digest(outcome.get('answer'))==digest(oracle(home)[lane[0]])
    require((outcome['status']=='PASS')==(exact and outcome.get('equivalent',True)),
            'independent answer differs')
    return outcome


def releases(home):
    plan=frozen(home)
    decisions={key:diagnose(home,key) for key in t.CASES}
    handoffs={}
    for key,decision in decisions.items():
        if decision['status']=='PASS':
            paths=panel(home,key,'diagnosis')
            receipt=dict(zip(('request','reply','meter'),map(sha,paths)))
            handoffs[key]=t.transfer(plan,key,decision,receipt)
    return decisions,handoffs


def verified(home):
    """Rebuild from original replies. Never trust internally consistent files alone."""
    decisions,handoffs=releases(home)
    for name,want in [('diagnoses',decisions),('handoffs',handoffs)]:
        require(digest(read(home/(name+'.json')))==digest(want),'changed '+name)
    return decisions,handoffs


def sequence(handoffs):
    return [(k,'diagnosis') for k in t.CASES]+[
        (lane,'repair') for lane in t.ORDER if lane[0] in handoffs]


def posted(home,lane,stage):
    plan=frozen(home)
    require(read(home/'lock.json')==dict(approval=permit(home),plan=PLAN),'approval differs')
    handoffs=verified(home)[1] if stage=='repair' else {}
    order=sequence(handoffs)
    require((lane,stage) in order,'unreleased')
    dispatch(home,lane,stage,plan,PLAN,t,order,handoffs)


def dispatch(home,lane,stage,plan,PLAN,t,order,handoffs):
    before=order[:order.index((lane,stage))]
    names=set()
    for earlier,action in before:
        req,raw,meter=panel(home,earlier,action)
        require(req.is_file() and meter.is_file(),'unfinished earlier request')
        names.update(p.name for p in (req,raw,meter) if p.is_file())
    require(len(before)<plan['max_calls'] and not (home/'closed.json').exists()
            and {p.name for p in (home/'calls').iterdir()}==names,'out of order or repeated')
    answer=handoffs.get(lane[0])
    config=plan['profile']
    allocate.check_transport(config)
    body=t.payload(plan,lane,answer)
    req,raw,meter=panel(home,lane,stage)
    require(not raw.exists() and not meter.exists(),'record conflict')
    write(req,dict(handoff=digest(answer) if answer is not None else None,
                   request=providers._decode(body),profile=config,plan=PLAN,lane=lane,
                   stage=stage,started_ns=time.time_ns()))
    mark=meter_for({})
    mark.update(status='INCOMPLETE',request_sha256=sha(req),reply_sha256=None)
    start=time.monotonic()
    try:
        with worker.deadline(300):
            data=providers._request(providers._settings(config),config,None,body)
        with raw.open('xb') as f:
            f.write(data)
        mark['reply_sha256']=sha(raw)
        mark.update(meter_for(read(raw)))
    except (TimeoutError,providers.ProviderTimeout):
        mark.update(status='TIMEOUT')
    except (OSError,ValueError,TypeError,RecursionError) as exc:
        mark.update(status='INCOMPLETE',error=type(exc).__name__)
    finally:
        elapsed=time.monotonic()-start
        if round(elapsed,4)>=300:
            mark['status']='TIMEOUT'
        mark['elapsed_seconds']=round(elapsed,4)
        write(meter,mark)
    print(lane,stage,mark['status'],mark['output_tokens'],mark['elapsed_seconds'],flush=True)


def collect(home,*,approval):
    """One run after operator confirmation. Persist proposals without executing any model code."""
    from tools import match61
    frozen(home)
    require(approval==permit(home),'unapproved scope')
    require(not any((home/k).exists() for k in ('calls','lock.json','diagnoses.json','handoffs.json','closed.json')),
            'earlier attempt exists')
    match61.check_local('7b')
    write(home/'lock.json',dict(approval=approval,plan=PLAN))
    (home/'calls').mkdir()
    for key in t.CASES:
        posted(home,key,'diagnosis')
    decisions,handoffs=releases(home)
    write(home/'diagnoses.json',decisions)
    write(home/'handoffs.json',handoffs)
    for lane in t.ORDER:
        if lane[0] in handoffs:
            posted(home,lane,'repair')
    write(home/'closed.json',{p.name:sha(p) for p in sorted((home/'calls').iterdir())})
