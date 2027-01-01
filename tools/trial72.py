"""Matched local feedback trials. The module entry point only replays saved records."""
from pathlib import Path
import subprocess
import tempfile
import time
import sys

from aura import providers, repair72 as r, feedback71 as prior_api
from aura.engineering import require, digest
from aura.queue import Queue
from tools.trace66 import read,write,sha,meter_for
from tools.trial70 import create,decode
from tools.trial71 import send

GATE='5ac7a38d1ea12e319e00c38655a7c2f3c0557511ba8431a67d15455dcec34d30'
HISTORY={'cycle_create':'4ee8bc07de08a41f26ff7e1dc379527d1561908e33ab41ca5c74a68e12a5c993',
         'clock_guided':'905be5ae309d9cd318d2a0bdbd9b38efdd280d7a7f2fb2d655d012e451319da7',
         'coverage_guided':'ee742b4ca4c0985fc720af19565f438c0873515f0f3a126c0d90174daf194b69'}
HISTORICAL='0878dded19f31af8fe9870533cf47ec932d7e22cc22f1d2f9cc0c920d9b64e79'


def plan():
    return dict(version='0.7.2',order=r.ORDER,profile=r.CONFIG,names=r.NAMES,contracts=r.CONTRACTS,
                seeds=r.SEEDS,verifier=GATE,prior=HISTORY,attempt_limit=1,max_calls=8,
                fresh=['burst','roundeven','saturate'],historical='coverage',
                arms={'failures':'six errors','balanced':'first three errors plus three prior passes'},
                rules=r.RULES,primary='complete corrections with zero regressions, per assignment',
                ratings={'T9':'1 to 2 only if balanced earns more full passes and wins at least one fresh pair',
                         'E5':'3 to 4 only if a historical model draft and two distinct fresh drafts are fully corrected without regression, verified independently with failure controls',
                         'other':'hold all remaining checkpoints, no general advantage or persistence credit'})


def oracle(base,domain,old,new=None):
    index=base/'ADMISSION.sha256'
    require(sha(index)==GATE,'wrong verifier')
    for row in index.read_text().splitlines():
        sig,name=row.split()
        require(sha(base/name)==sig,'verifier changed')
    with tempfile.TemporaryDirectory() as tmp:
        a,b=Path(tmp)/'old.txt',Path(tmp)/'new.txt'
        create(a,old)
        args=['feedback',domain,str(a)]
        if new is not None:
            create(b,new)
            args=[domain,str(a),str(b)]
        blob=subprocess.check_output([sys.executable,'-IBS',str(base/'verify.py'),*args],timeout=90)
    record=providers._decode(blob)
    if new is not None:
        r.decision(domain,old,new,record)
    return record


def archive(path):
    require(sha(path/'summary.json')==HISTORICAL,'wrong v0.7.1 results')
    history=read(path/'summary.json')['results']
    carry={}
    for role,pin in HISTORY.items():
        folder=path/role
        raw=(folder/'source.txt').read_text()
        require(sha(folder/'reply.json')==pin and raw==decode('tool',read(folder/'reply.json'))
                and history[role]['source_sha256']==r.lang.fingerprint(raw),'prior source changed')
        if role=='coverage_guided':
            require(raw==r.SEEDS['coverage'] and history[role]['outcome']=='HELD','not prior failure')
        else:
            domain=role.split('_')[0]
            normalized=prior_api.canonical(domain,raw)
            require(history[role]['outcome']=='PASS' and prior_api.guard('cycle',normalized,read(folder/'check.json')),
                    'missing prior approval')
            carry[role]=raw
    return carry


def ask(main,role,body,lesson,ticket,live=False):
    folder=main/'calls'/role
    record=dict(role=role,plan=digest(plan()),request=providers._decode(body),profile=r.CONFIG,handoff=digest(lesson))
    if live:
        send(folder,record,body,ticket)
    saved=read(folder/'request.json')
    require(digest({k:v for k,v in saved.items() if k not in ('ticket','started_ns')})==digest(record),
            'request changed')
    meter=read(folder/'meter.json')
    require(meter['request_sha256']==sha(folder/'request.json'),'request hash')
    if meter['status']!='OK':
        return None,meter['status']
    require(0<=meter['elapsed_seconds']<300 and meter['reply_sha256']==sha(folder/'reply.json'),'bad receipt')
    reply=read(folder/'reply.json')
    require(all(meter[k]==v for k,v in meter_for(reply).items()),'meter changed')
    return decode('tool',reply),'OK'


def preflight(home,base):
    archive(home/'prior')
    write(home/'plan.json',plan())
    (home/'feedback').mkdir()
    for domain,seed in r.SEEDS.items():
        data=oracle(base,domain,seed)
        for arm in ('failures','balanced'):
            r.payload(domain+'_'+arm,data)
        write(home/'feedback'/(domain+'.json'),data)


def prepare(root,base):
    require(digest(read(root/'plan.json'))==digest(plan()),'scope changed')
    pool={}
    for domain,seed in r.SEEDS.items():
        fresh=oracle(base,domain,seed)
        require(digest(fresh)==digest(read(root/'feedback'/(domain+'.json'))),'changed coaching data')
        pool[domain]=fresh
    return pool


def run_one(home,base,role,pool,transport):
    domain,arm=role.split('_')
    seed=r.SEEDS[domain]
    lesson=r.lesson(role,pool)
    lane=home/'queues'/role
    lane.mkdir()
    queue=Queue(lane/'run.db')
    job=r.manifest(domain,pool)
    queue.create(job,cap=1,attempt_limit=1)
    actor='worker-'+role
    builder='builder-'+role
    packet=queue.claim(domain,builder,seconds=900)
    ticket=packet['ticket']
    queue.pickup(domain,builder,ticket,actor)
    require(packet['brief']==r.CONTRACTS[domain] and packet['instructions']==r.RULES
            and packet['files']=={domain+'.py':r.routine(domain,seed)},'wrong assignment')
    rec=dict(domain=domain,arm=arm,parent=r.lang.fingerprint(seed),handoff=digest(lesson),
             outcome='HELD',reason='INVALID_PROPOSAL')
    failure='INVALID_PROPOSAL'
    try:
        raw,status=transport(role,r.payload(role,pool),lesson,ticket)
        rec['transport']=status
        if status!='OK':
            failure='TIMEOUT' if status=='TIMEOUT' else 'REQUEST_FAILED'
            raise ValueError(status)
        require(type(raw) is str and raw.isascii() and len(raw)<=4096,'bad answer size')
        create(home/'candidates'/(role+'.txt'),raw)
        rec['source_sha256']=r.lang.fingerprint(raw)
        r.tree(domain,raw)
        rec['shown']=r.measure(domain,raw,lesson['rows'])
        rec['public']=r.measure(domain,raw,pool['failures']+pool['preserve'])
        grade=oracle(base,domain,seed,raw)
        write(home/'checks'/(role+'.json'),grade)
        decision=r.decision(domain,seed,raw,grade)
        rec.update(proof=digest(grade),gained=grade['gained'],lost=grade['lost'],passed=grade['passed'],
                   total=grade['total'],heldout=grade['heldout'])
        require(decision=='PASS',decision)
        require(rec['public']['passed']==9,'EXAMPLE_FAILURE')
        require(grade['gained']>0,'NO_GAIN')
        files={domain+'.py':r.routine(domain,raw)}
        require(files!=packet['files'],'UNCHANGED')
    except (ValueError,TypeError,ArithmeticError,RecursionError,SyntaxError) as exc:
        queue.fail_build(domain,builder,ticket,failure,worker=actor)
        rec['reason']=str(exc)[:140]
    else:
        handle=queue.submit(domain,dict(ticket=ticket,files=files),worker=actor)
        verdict=queue.check(domain,'independent-qa',handle)
        rec.update(candidate=verdict['candidate'],baseline=verdict['baseline']['status'])
        rec['reason']='QUEUE_CHECK'
        if verdict['status']=='PASS':
            queue.join('integration')
            rec['reason']='INTEGRATION'
            if queue.snapshot()['state']=='READY_FOR_REVIEW':
                create(home/'accepted'/(role+'.txt'),raw)
                rec.update(outcome='PASS',reason='VERIFIED')
    state=queue.snapshot()
    write(lane/'events.json',dict(events=state['events']))
    rec.update(queue=state['state'],queue_plan=state['plan_id'],
               integration=state.get('integration',{}).get('status','NOT_TESTED'))
    print(role,rec['reason'],rec.get('gained'),rec.get('lost'),flush=True)
    return rec


def execute(home,base,pools,transport):
    for name in ('queues','candidates','checks','accepted','calls'):
        (home/name).mkdir()
    results={}
    for role in r.ORDER:
        require(role not in results and len(results)<plan()['max_calls'],'unexpected call')
        results[role]=run_one(home,base,role,pools[role.split('_')[0]],transport)
    summary=dict(plan=digest(plan()),calls=list(results),results=results)
    write(home/'summary.json',summary)
    return summary


def collect(main,*,approval):
    require(approval==digest(plan()),'wrong scope')
    base=main.parent/'validation/independent'
    archive(main/'prior')
    pools=prepare(main,base)
    write(main/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    result=execute(main,base,pools,lambda *a:ask(main,*a,live=True))
    write(main/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(main):
    require(digest(plan())==read(main/'lock.json')['approval'],'changed approval')
    base=main.parent/'validation/independent'
    archive(main/'prior')
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp)
        result=execute(home,base,prepare(main,base),lambda *a:ask(main,*a))
        require(digest(result)==digest(read(main/'summary.json'))==read(main/'closed.json')['summary'],
                'changed result')
        require(set(result['calls'])=={p.name for p in (main/'calls').iterdir()},'unexpected call')
        for name in ('candidates','checks','accepted'):
            def inventory(root):
                return {p.name:sha(p) for p in (root/name).iterdir()}
            require(inventory(main)==inventory(home),'changed artifacts')


if __name__=='__main__':
    replay(Path(sys.argv[1]))
