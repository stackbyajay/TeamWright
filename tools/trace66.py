"""One counterbalanced local comparison, with a separate offline replay."""
import hashlib
import json
from pathlib import Path
from aura import trace66 as t, providers
from aura.engineering import digest,require


def read(p):
    return providers._decode(p.read_bytes())


def write(p,record):
    with p.open('x') as f:
        json.dump(record,f,indent=2,allow_nan=False)


def plan_from_prior(home):
    helpers={}
    for k,name in zip('ab',t.PINS):
        reply=read(home/'prior'/(k+'.reply'))
        receipt=read(home/'prior'/(k+'-1.json'))
        review=read(home/'prior'/('review-'+k+'.json'))
        files=providers._decode(reply['message']['content'])
        require(reply['model']==receipt['reported_model']==t.CONFIG['model'] and
                receipt['candidate']==digest(files)==review['candidate'] and
                receipt['ticket']==review['ticket'] and review['status']=='PASS','wrong helper history')
        helpers[name]=files[name+'.py']
    return t.make_plan(helpers)


PLAN='05646b0a4a7fe14852347a28cd2903643592a67d6bd1f29270fa12eb2f8014f9'
ANSWER_SHA='db45327a5f713818afeb1c55e01e60324357d7a5f82f2f810452bfceb1ba7871'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def frozen(home):
    plan=read(home/'plan.json')
    answers=home.parent/'validation/independent/answers.json'
    require(digest(plan)==PLAN and sha(home/'plan.json')==
            '2a73ffeeaf6cbbd5e403678807ed3db4e22b9868615ec93dd29786f4fe0152ec' and
            digest(plan_from_prior(home))==PLAN, 'changed plan or sources')
    require(sha(answers)==ANSWER_SHA and
            digest(read(answers))==digest({k:t.truth(k,v) for k,v in plan['cases'].items()}),
            'independent diagnoses disagree')
    return plan


def permit(home):
    return digest(dict(home=str(home.resolve()),plan=PLAN,oracle=ANSWER_SHA,
                       collector=sha(Path(__file__)),formatter=sha(Path(t.__file__)),
                       live='one local paired comparison'))


def reply_status(reply):
    message=reply.get('message',{})
    if not isinstance(message,dict) or any(d.get('truncated',False) is not False
                                           for d in (reply,message)):
        return 'INVALID_RESPONSE'
    if (reply.get('model')!=t.CONFIG['model'] or reply.get('done') is not True or
        any(k in reply for k in ('remote_model','remote_host','error'))):
        return 'INVALID_RESPONSE'
    count,inp=reply.get('eval_count'),reply.get('prompt_eval_count')
    if any(type(x) is not int or x<=0 for x in (count,inp)):
        return 'UNMETERED'
    if count>512 or inp+512>4096:
        return 'OVER_LIMIT'
    if reply.get('done_reason')=='length':
        return 'LIMIT_REACHED'
    return 'OK' if reply.get('done_reason')=='stop' else 'INCOMPLETE'


def meter_for(reply):
    count=reply.get('eval_count')
    return dict(status=reply_status(reply),reason=reply.get('done_reason'),
                output_tokens=count,prompt_tokens=reply.get('prompt_eval_count'),
                at_token_ceiling=(count==512))


def panel(home,lane,stage):
    base=home/'calls'/(lane+'-'+stage)
    return tuple(base.with_suffix('.'+kind) for kind in ['start','reply','meter'])


def posted(home,lane,stage,answer=None):
    """Spend a call once before transport. Never execute or edit a returned program."""
    from aura import allocate,worker
    import time
    plan=frozen(home)
    require(lane in t.ORDER and stage in ('diagnosis','repair'),'unknown call')
    require(read(home/'lock.json')==dict(approval=permit(home),plan=PLAN),'approval differs')
    if stage=='repair':
        require(all(panel(home,k,'diagnosis')[2].exists() for k in t.ORDER),'diagnoses still open')
        verdict=diagnose(home,lane)
        require(verdict['status']=='PASS' and digest(answer)==digest(verdict['answer']),
                'repair needs verified diagnosis')
    else:
        require(answer is None,'unexpected answer')
    config=plan['profile']
    allocate.check_transport(config)
    body=t.payload(plan,lane,answer)
    req,raw,meter=panel(home,lane,stage)
    require(not raw.exists() and not meter.exists() and
            len(list(req.parent.glob('*.start')))<8,'spent or exhausted')
    write(req,dict(request=providers._decode(body),profile=config,plan=PLAN,lane=lane,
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
    except (OSError,ValueError,RecursionError) as exc:
        mark.update(status='INCOMPLETE',error=type(exc).__name__)
    finally:
        elapsed=time.monotonic()-start
        if elapsed>=300:
            mark['status']='TIMEOUT'
        mark['elapsed_seconds']=round(elapsed,4)
        write(meter,mark)
    print(lane,stage,json.dumps(mark),flush=True)


def recorded(home,lane,stage,answer=None):
    """Rebuild the exact wire request and reconcile the reply and budget."""
    plan=frozen(home)
    req,raw,meter=panel(home,lane,stage)
    start,mark=read(req),read(meter)
    want=dict(lane=lane,stage=stage,profile=plan['profile'],plan=PLAN,
              request=providers._decode(t.payload(plan,lane,answer)),started_ns=start['started_ns'])
    require(type(start['started_ns']) is int and start['started_ns']>0 and
            digest(start)==digest(want) and sha(req)==mark['request_sha256'] and
            (sha(raw) if raw.is_file() else None)==mark['reply_sha256'],'record changed')
    require(type(mark['elapsed_seconds']) in (int,float) and mark['elapsed_seconds']>=0,
            'bad time receipt')
    if mark['status'] in ('TIMEOUT','INCOMPLETE'):
        return mark['status'],None
    reply=read(raw)
    expected=meter_for(reply)
    require(digest(expected)==digest({k:mark[k] for k in expected}) and
            mark['elapsed_seconds']<=300,'usage mismatch')
    if mark['status']!='OK':
        return mark['status'],None
    try:
        require(reply['message']['role']=='assistant','unexpected role')
        return 'OK',providers._decode(providers._content(reply,'ollama'))
    except (KeyError,TypeError,ValueError,RecursionError):
        return 'INVALID_FORMAT',None


def diagnose(home,lane):
    status,answer=recorded(home,lane,'diagnosis')
    if status!='OK':
        return dict(status=status)
    key=lane.split('-')[0]
    plan=frozen(home)
    try:
        verdict=t.grade(key,plan['cases'][key],answer)
    except (TypeError,ValueError,RecursionError):
        return dict(status='INVALID_FORMAT')
    exact=digest(answer)==digest(read(home.parent/'validation/independent/answers.json')[key])
    require((verdict['status']=='PASS')==exact,'independent decision differs')
    return verdict


def collect(home,*,approval):
    """One serial session with independent chat contexts. No automatic repeat attempts."""
    from tools import match61
    frozen(home)
    require(approval==permit(home),'scope not approved')
    require(not (home/'calls').exists() and not (home/'lock.json').exists(),'already started')
    match61.check_local('7b')
    write(home/'lock.json',dict(approval=approval,plan=PLAN))
    (home/'calls').mkdir()
    for lane in t.ORDER:
        posted(home,lane,'diagnosis')
    verdicts={lane:diagnose(home,lane) for lane in t.ORDER}
    write(home/'diagnoses.json',verdicts)
    for lane in t.ORDER:
        if verdicts[lane]['status']=='PASS':
            posted(home,lane,'repair',verdicts[lane]['answer'])
    write(home/'closed.json',{p.name:sha(p) for p in sorted((home/'calls').iterdir())})
