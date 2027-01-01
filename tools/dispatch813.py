"""Offline review candidate. Only a synthetic fixture transport may issue requests."""
import argparse
import fcntl
import json
import os
import platform
import secrets
import sys
import time
from hashlib import sha256
from pathlib import Path

from aura import carbon813 as carbon, handoff813 as hand, protocol813 as gate
from aura.engineering import digest, require, unique_object
from aura.reference812 import wire, MAX_STAGE, MODEL, INPUT, OUTPUT
from tools import qualify813 as q

RUN = 'teamwright-public-rehearsal'
CAP = 40 * MAX_STAGE
FROZEN = 'b8b085024dc1827f88a3656699dcb50afae94f084c9a45304e5f729e406f5ef8'
# No operator release commitments are distributed with this public rehearsal.
RELEASES = dict.fromkeys(('diagnose1','repair1','diagnose2','repair2'), '0' * 64)
FILES = ('aura/__init__.py','aura/ramp_trace.py','aura/carbon813.py','aura/handoff813.py',
         'aura/verify813.py','tools/dispatch813.py','aura/assignments813.py','aura/protocol813.py',
         'aura/engineering.py','aura/reference812.py','aura/oracles813.py','tools/qualify813.py')
STAGES = ('diagnose','repair')
CHECKS = ('access','quota','price_4_20','bounded_input_including_overhead',
          'single_operator_no_duplicate','unchanged_host_and_account')
TASKS = {x['id']:x for x in q.tasks.public_tasks()}


def read(path):
    return json.loads(Path(path).read_bytes(),object_pairs_hook=unique_object,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('invalid number')))


def save(path, obj):
    """Exclusive creation. Torn writes are a hold, never authority to resend."""
    with path.open('xb') as stream:
        stream.write(wire(obj)+b'\n')
        stream.flush()
        os.fsync(stream.fileno())
    fd=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def ids(panel):
    require(type(panel) is int and panel in (1,2),'invalid panel')
    return [f'{name}-{i:02d}' for i in (2*panel-1,2*panel) for name in q.CATEGORIES]


def code_pin():
    return digest({name:sha256((q.ROOT/name).read_bytes()).hexdigest() for name in FILES})


def manifest():
    require(digest(q.prepare())==FROZEN and MAX_STAGE==180224 and 40*MAX_STAGE<=CAP,
            'plan drift or budget mismatch')
    rows={}
    for p in (1,2):
        for stage in STAGES:
            for tag in ids(p):
                body=carbon.build(TASKS[tag],stage)
                size=len(wire(body))
                require(size<=INPUT,'oversize packet')
                rows[tag+'.'+stage]=dict(sha256=digest(body),bytes=size)
    return dict(run=RUN, frozen=FROZEN, code=code_pin(), model=MODEL, tier='standard',
                thinking='medium', owner='example-owner', operator='example-operator', host='offline', cap_microusd=CAP,
                max_input=INPUT,max_output_including_thinking=OUTPUT,requests=rows)


def environment(m,mode):
    # Stable across processes. No credentials, account identifiers or hostnames in the report.
    host=Path('/etc/machine-id').read_bytes().strip()
    require(host and sys.platform=='linux' and sys.version_info>=(3,11),'unsupported host')
    return digest([digest(m),mode,sha256(host).hexdigest(),os.getuid(),str(Path.home()),sys.version,platform.machine()])


def exact(tag, diagnosis, env):
    plan=hand.plan_for(tag,env)
    roles=plan['roles']
    events=[gate.event(plan,roles['diagnostician'],'reserve_diagnosis',plan['context']['task']),
            gate.event(plan,roles['diagnostician'],'diagnose',diagnosis)]
    try:
        return gate.replay(plan,events,current=plan['context'])['status']=='COMMIT_READINGS'
    except ValueError:
        return False


def decide(tag,diagnosis,env,commits,readings):
    plan=hand.plan_for(tag,env)
    require(set(commits)==set(readings)=={'chatgpt','muse'},'missing review')
    for actor,v in readings.items():
        require(v['actor']==actor and hand.commitment(plan,diagnosis,v)==commits[actor],
                'changed reader commitment')
    if not all(v[k] is True for v in readings.values() for k in ('mechanism','accurate','no_fix')):
        return False
    return hand.review(plan,diagnosis,commits,readings)['status']=='REPAIR_ELIGIBLE'


def prepare_votes(report,actor,judgments):
    """Local reader utility. Never synthesize judgment from a model's predictions."""
    require(actor in ('chatgpt','muse'),'reader')
    expect={k.split('.')[0]:v['answer'] for k,v in report['rows'].items()
            if k.endswith('.diagnose') and v['status']=='EXACT'}
    require(set(judgments)==set(expect),'supply one reading per exact diagnosis')
    commits,readings={},{}
    for tag,answer in expect.items():
        j=judgments[tag]
        require(set(j)=={'why','mechanism','accurate','no_fix'},'reading fields')
        plan=hand.plan_for(tag,report['environment'])
        v=hand.reading(plan,answer,actor,nonce=secrets.token_hex(32),**j)
        readings[tag]=v
        commits[tag]=hand.commitment(plan,answer,v)
    return commits,readings


def allowed(rows,env,panel,votes):
    expected={t for t in ids(panel) if rows[t+'.diagnose']['status']=='EXACT'}
    require(type(votes) is dict and set(votes)==expected,'incomplete review coverage')
    result=[]
    for tag in sorted(expected):
        row=votes[tag]
        require(set(row)=={'commits','readings'},'review envelope')
        if decide(tag,rows[tag+'.diagnose']['answer'],env,**row):
            result.append(tag)
    return result


def validate_preflight(preflight,env,panel,stage):
    now=time.time()
    stamp=preflight.get('checked_utc')
    require(type(stamp) is int and 0<=now-stamp<=3600,'expired preflight')
    expected=dict(run=RUN,environment=env,panel=panel,stage=stage,checked_utc=stamp,
                  **dict.fromkeys(CHECKS,True))
    require(digest(preflight)==digest(expected),'missing preflight')


def check_usage(row):
    u=row['usage']
    i,o,t,c,n=[u[k] for k in ('input','output','thinking','cached','total')]
    require(all(type(k) is int and k>=0 for k in (i,o,t,c,n)) and
            c<=i and 0<i<=INPUT and o+t<=OUTPUT and n==i+o+t and
            row['list_price_microusd']==4*i+20*(o+t)<=MAX_STAGE,'unreconciled cost')


def record(home,label,entry):
    save(home/label,dict(entry=entry,sha256=digest(entry)))
    # Separate append log detects the loss of both marker and receipt.
    with (home/'history').open('ab') as audit:
        audit.write(wire([label,digest(entry)])+b'\n')
        audit.flush()
        os.fsync(audit.fileno())


def restore(path):
    data=read(path)
    require(data['sha256']==digest(data['entry']),'damaged journal')
    return data['entry']


def _state(home,m,env,mode):
    history=home/'history'
    lines=history.read_bytes().splitlines() if history.exists() else []
    known={f.name:digest(restore(f)) for f in home.iterdir()
           if f.suffix in ('.reserved','.receipt','.grant')}
    require(len(lines)==len(known) and set(lines)=={wire([k,v]) for k,v in known.items()},
            'journal loss or damaged append log')
    rows={}
    previous=digest([RUN,env,mode])
    total=0
    active=True
    for p in (1,2):
        for stage in STAGES:
            key=stage+str(p)
            grant=home/(key+'.grant')
            if not grant.exists():
                active=False
                continue
            entry=restore(grant)
            require(active and entry['previous']==previous and entry['stage']==key and
                    entry['environment']==env,'stage or environment mismatch')
            targets=ids(p) if stage=='diagnose' else allowed(rows,env,p,entry['votes'])
            previous=digest(entry)
            for tag in targets:
                k=tag+'.'+stage
                reserve=home/(k+'.reserved')
                receipt=home/(k+'.receipt')
                if not reserve.exists():
                    require(not receipt.exists(),'orphaned receipt')
                    active=False
                    continue
                req=restore(reserve)
                require(active and req['previous']==previous and req['request']==m['requests'][k]['sha256']
                        and req['key']==k and req['reserve']==MAX_STAGE,'invalid reservation')
                if not receipt.exists():
                    rows[k]=dict(status='HOLD',reserve=MAX_STAGE)
                    active=False
                    continue
                row=restore(receipt)
                require(row['reservation']==digest(req) and row['request']==req['request']
                        and row['started']==req['utc'],'receipt mismatch')
                if row['status'] not in ('HOLD','INVALID_ANSWER'):
                    if stage=='diagnose':
                        expected='EXACT' if exact(tag,row['answer'],env) else 'WRONG'
                        require(row['status']==expected,'diagnosis status mismatch')
                    else:
                        require(row['status']=='INSPECT_SOURCE' and row['source_sha256']==
                                sha256(row['answer']['source'].encode()).hexdigest(),'source mismatch')
                rows[k]=row
                previous=digest(row)
                if row['status']=='HOLD':
                    active=False
                    continue
                check_usage(row)
                total+=row['list_price_microusd']
    # Detect a missing grant, including dangling markers after an interrupted stage.
    existing={f.name.rsplit('.',1)[0] for f in home.iterdir()
              if f.suffix in ('.reserved','.receipt')}
    require(existing==set(rows) and len(rows)<=40 and total<=CAP,'journal incomplete')
    return rows,previous,total


def packet(m,env,mode,rows,p,stage):
    selected={k:v for k,v in rows.items() if k.split('.')[0] in ids(p) and k.endswith('.'+stage)}
    held=[k for k,r in rows.items() if r['status']=='HOLD']
    known=sum(r['list_price_microusd'] for k,r in rows.items() if k not in held)
    return dict(run=RUN,manifest=digest(m),environment=env,mode=mode,panel=p,stage=stage,rows=selected,
                cumulative_microusd=None if held else known,known_microusd=known,
                reserved_unknown_microusd=len(held)*MAX_STAGE,uncertain=held,attempts=len(rows))


def _run(home,p,stage,m,mode,transport=None,preflight=None,release=None,votes=None):
    require(stage in STAGES and mode in ('LIVE','FIXTURE'),'invalid request')
    status_only=transport is None
    require(status_only or mode=='FIXTURE','live issue disabled in offline candidate')
    require(status_only or (transport is not carbon.post and home!=live_home()),
            'fixture transport only')
    ids(p)
    env=environment(m,mode)
    require(not home.is_symlink(),'unsafe state')
    if status_only:
        # Missing state is unknown, including a lock-only directory after a crash.
        require(home.is_dir() and all((home/name).is_file() for name in
                ('lock','history','diagnose1.grant')),'missing journal, status unknown')
    else:
        home.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(home.stat().st_uid==os.getuid() and not home.stat().st_mode&0o077,'private state required')
    with (home/'lock').open('rb' if status_only else 'ab') as lock:
        fcntl.flock(lock,(fcntl.LOCK_SH if status_only else fcntl.LOCK_EX)|fcntl.LOCK_NB)
        rows,previous,total=_state(home,m,env,mode)
        def verify_snapshot(pending=None):
            require(os.path.samestat(os.fstat(lock.fileno()),(home/'lock').stat()),
                    'journal lock changed')
            # A durable reservation with no receipt replays as an unresolved
            # attempt. Verify it including the history entry before transport.
            expected=rows if pending is None else {**rows,pending:dict(status='HOLD',reserve=MAX_STAGE)}
            require(digest(_state(home,m,env,mode))==digest((expected,previous,total)),
                    'journal changed during dispatch')
        def report():
            verify_snapshot()
            return dict(packet(m,env,mode,rows,p,stage),tip=previous)
        if status_only:
            return report()
        key=stage+str(p)
        require(not any(r['status']=='HOLD' for r in rows.values()),'unresolved charge')
        validate_preflight(preflight,env,p,stage)
        if p==2:
            require((home/'repair1.grant').exists(),'first panel incomplete')
            a=allowed(rows,env,1,restore(home/'repair1.grant')['votes'])
            require(all(t+'.repair' in rows for t in a),'first repairs incomplete')
        if stage=='diagnose':
            require(votes is None,'no diagnosis history allowed')
            targets=ids(p)
        else:
            require(all(t+'.diagnose' in rows for t in ids(p)),'diagnoses incomplete')
            targets=allowed(rows,env,p,votes)
        require(sha256(release['token'].encode()).hexdigest()==RELEASES[key] and
                release['run']==RUN and release['manifest']==digest(m) and
                release['stage']==key and release['targets']==targets and
                (votes is None or release.get('votes_sha256')==digest(votes)),'wrong release')
        grant=home/(key+'.grant')
        if grant.exists():
            entry=restore(grant)
            require(entry['release']==digest(release) and entry['votes']==votes,
                    'stage previously bound to different inputs')
            require(any(t+'.'+stage not in rows for t in targets),'stage already complete')
        else:
            require(release['tip']==previous,'stale review checkpoint')
            entry=dict(stage=key,environment=env,previous=previous,votes=votes,release=digest(release))
            record(home,key+'.grant',entry)
            previous=digest(entry)
        for tag in targets:
            k=tag+'.'+stage
            if k in rows:
                continue
            verify_snapshot()
            require(len(rows)<40 and total+MAX_STAGE<=CAP,'budget exhausted')
            validate_preflight(preflight,env,p,stage)
            require(code_pin()==m['code'] and environment(m,mode)==env,'context drift')
            body=carbon.build(TASKS[tag],stage)
            require(digest(body)==m['requests'][k]['sha256'],'request changed')
            req=dict(key=k,request=digest(body),previous=previous,reserve=MAX_STAGE,
                     preflight=preflight,utc=time.time())
            record(home,k+'.reserved',req)
            require(digest(restore(home/(k+'.reserved')))==digest(req),'reservation changed')
            verify_snapshot(pending=k)
            start=time.monotonic()
            row=dict(reservation=digest(req),request=digest(body),started=req['utc'])
            try:
                response=transport(body)
                billing=carbon.meter(response)
                check_usage(billing)
                # An interim token count does not establish the final charge.
                if response.get('status')!='completed':
                    row['provisional_usage']=billing['usage']
                    raise ValueError('completion unconfirmed')
                row.update(billing)
            except Exception as error:
                row.update(status='HOLD',reserve=MAX_STAGE,error_type=type(error).__name__)
            else:
                try:
                    ans=carbon.answer(TASKS[tag],stage,response)
                    state='INSPECT_SOURCE'
                    if stage=='diagnose':
                        state='EXACT' if exact(tag,ans,env) else 'WRONG'
                    else:
                        row['source_sha256']=sha256(ans['source'].encode()).hexdigest()
                    row.update(answer=ans,status=state)
                except (ValueError,KeyError,TypeError,IndexError,UnicodeError):
                    row.update(status='INVALID_ANSWER')
            row.update(elapsed_ms=round((time.monotonic()-start)*1000))
            record(home,k+'.receipt',row)
            rows[k]=row
            previous=digest(row)
            if row['status']=='HOLD':
                break
            total+=row['list_price_microusd']
        return report()


def live_home():
    return Path.home()/'.local'/'state'/'teamwright'/RUN


def main():
    os.umask(0o077)
    a=argparse.ArgumentParser(description=__doc__)
    sp=a.add_subparsers(required=True,dest='action')
    preview=sp.add_parser('preview')
    preview.add_argument('--bodies',action='store_true')
    for action in ('status','issue'):
        op=sp.add_parser(action)
        op.add_argument('panel',type=int,choices=[1,2])
        op.add_argument('stage',choices=STAGES)
        if action=='issue':
            op.add_argument('--release',required=True)
            op.add_argument('--preflight',required=True)
            op.add_argument('--votes')
    ballot=sp.add_parser('commit')
    ballot.add_argument('actor',choices=['muse','chatgpt'])
    ballot.add_argument('report')
    ballot.add_argument('judgments')
    ballot.add_argument('private')
    args=a.parse_args()
    if args.action=='issue':
        a.error('live issue disabled in offline candidate')
    m=manifest()
    if args.action=='preview':
        env=environment(m,'LIVE')
        data=dict(manifest=digest(m),environment=env,tip=digest([RUN,env,'LIVE']),plan=m,
                  preflight=dict(run=RUN,environment=env,panel=1,stage='diagnose',checked_utc=None,
                                 **dict.fromkeys(CHECKS,False)))
        if args.bodies:
            data['bodies']={k+'.'+s:carbon.build(t,s) for k,t in TASKS.items() for s in STAGES}
    elif args.action=='commit':
        report=read(args.report)
        require(report['manifest']==digest(m) and report['run']==RUN and report['mode']=='LIVE'
                and report['stage']=='diagnose' and not report['uncertain']
                and set(report['rows'])=={t+'.diagnose' for t in ids(report['panel'])},
                'complete live diagnostic report needed')
        data,reveals=prepare_votes(report,args.actor,read(args.judgments))
        save(Path(args.private),reveals)
    else:
        data=_run(live_home(),args.panel,args.stage,m,'LIVE')
    print(wire(data).decode('ascii'))
    if data.get('uncertain'):
        raise SystemExit(2)


if __name__=='__main__':
    main()
