"""Paired fixed and adaptive measurements. The public command only replays receipts."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time

from aura import catalog78, evidence79 as h, providers, tools70
from aura.engineering import digest,require
from aura.queue import Queue
from tools import trial75 as qops, trial77
from tools.trace66 import read,write,sha
from tools.trial70 import create

GATE='31380d356f695d71ce27fd10f1e371ca314745975a35d4dfdd720005f9868106'
PRIOR='48a63c800efdbade5c92fcbdd8a0bbf608f1eabbed8733055c0f7ea446906007'
PARENT='413d9a5a277e97cb7612a1788a63d5a30ec7e6200369bb3c58ba6108da536b70'
ARCHIVE='6881a950b56f2949d719806059e92615bcb1702dfe48cb0edc17db020b3eafb8'
FOLDERS=('queues','calls','answers','candidates','checks','accepted')


def plan(home):
    folder=home/'archive'
    require(digest(trial77.inventory(folder))==ARCHIVE and
            digest(read(folder/'summary.json'))==read(folder/'closed.json')['summary']==PARENT
            and digest(read(folder/'architecture.json'))==digest(read(home/'architecture-base.json')),
            'changed parent')
    bank=read(home/'prior.json')
    require(digest(bank)==PRIOR,'changed catalog')
    archive=read(folder/'summary.json')
    earlier=read(folder/'plan.json')
    drafts=dict(h.SEEDS)
    for d,key in h.PARENT_ROLES.items():
        raw=(folder/'candidates'/(key+'.txt')).read_text()
        rec=archive['results'][key]
        require(rec['domain']==d and rec['reason']=='REGRESSION' and rec['lost_draft']>0 and
                tools70.fingerprint(raw)==rec['source'] and earlier['seeds'][d]==h.SEEDS[d] and
                earlier['contracts'][d]==h.CONTRACTS[d],'unconfirmed failure')
        drafts[d]=raw
    return dict(version='0.7.9',domains=h.DOMAINS,fresh=h.FRESH,history=h.HISTORY,
                arms=h.ARMS,order=h.ORDER,contracts=h.CONTRACTS,names=h.NAMES,seeds=h.SEEDS,drafts=drafts,
                inputs=h.INPUTS,probes=h.PROBES,totals=h.TOTALS,system=h.SYSTEM,format=h.FORMAT,rules=h.RULES,
                verifier=GATE,prior=PRIOR,parent=PARENT,archive=ARCHIVE,profile=h.CONFIG,
                max_calls=16,attempt_limit=1,ceilings=dict(context=4096,seconds=300,generated=512,calls=1,
                    measurements=32,visible=8,reserved=1),
                isolation='Only the eight measurements may differ. No draft or arm labels.',
                scoring='Report fresh and archived tasks separately. Require full verification and zero losses.',
                ratings=dict(T9='1 to 2 only for a dynamic fresh lead plus dynamic-only success in both groups.'))


def oracle(base,d,old,exposed,new=None):
    gate=base/'ADMISSION.sha256'
    require(sha(gate)==GATE,'wrong grader')
    for line in gate.read_text().splitlines():
        key,name=line.split()
        require(sha(base/name)==key,'changed independent file')
    with tempfile.TemporaryDirectory() as tmp:
        seed,candidate,inputs=[Path(tmp)/n for n in ('seed','candidate','exposure')]
        create(seed,old)
        create(inputs,json.dumps(exposed))
        args=['rows',d,str(seed),str(inputs)]
        if new is not None:
            require(len(exposed)==33 and exposed[-1]==h.PROBES[d],'bad exposure')
            create(candidate,new)
            args=[d,str(seed),str(candidate),str(inputs)]
        data=providers._decode(subprocess.check_output([sys.executable,'-IBS',str(base/'verify.py'),*args],timeout=120))
    if new is not None:
        h.grade(d,old,new,data)
    else:
        require(data['old_sha256']==tools70.fingerprint(old) and [r[:-2] for r in data['rows']]==exposed,
                'measurement drift')
        h.validate(d,data['rows'])
    return data


def prepare(home,base,spec,*,init=False):
    require(digest(spec)==digest(plan(home)),'scope drift')
    def confirm(path,data):
        if init:write(path,data)
        require(digest(data)==digest(read(path)),'changed '+path.name)
    confirm(home/'plan.json',spec)
    if init:
        for name in ('public','probes','measurements'):(home/name).mkdir()
    bank=read(home/'prior.json')
    routes={}
    prepared={}
    for d in spec['domains']:
        require(not catalog78.search(bank,PRIOR,d,h.NAMES[d]),'prior tool changes comparison')
        routes[d]=dict(action='COMPARE',bank=PRIOR,tried=[])
        draft=spec['drafts'][d]
        first=oracle(base,d,draft,h.INPUTS[d])['rows']
        extra=h.neighbors(d,first)
        second=oracle(base,d,draft,extra+[h.PROBES[d]])['rows']
        rows=first+second[:-1]
        measured=h.measurements(d,rows,draft)
        probe=second[-1]
        require(h.failed(probe) and h.outputs(d,draft,[probe])==[probe[-2]],'ineffective reserved probe')
        confirm(home/'measurements'/(d+'.json'),measured)
        confirm(home/'probes'/(d+'.json'),dict(row=probe))
        for arm in h.ARMS:
            panel=h.packet(d,arm,measured,draft)
            confirm(home/'public'/(d+'_'+arm+'.json'),panel)
        require(measured['indices']['fixed']!=measured['indices']['dynamic'],'no treatment difference')
        prepared[d]=(measured,probe,draft)
    confirm(home/'routes.json',routes)
    return prepared,routes


def seal(home):
    path=home/'run-source.sha256'
    index={}
    for row in path.read_text().splitlines():
        pin,name=row.split('  ')
        item=(home.parent/name).resolve()
        require(name not in index and item.is_relative_to(home.parent.resolve()) and
                sha(item)==pin,'source drift '+name)
        index[name]=pin
    require({'TeamWright/aura/evidence79.py','TeamWright/aura/catalog78.py','TeamWright/tools/trial79.py',
             'evidence/plan.json','evidence/routes.json','evidence/prior.json','validation/independent/ADMISSION.sha256'}<=index.keys(),'missing input')
    return sha(path)


def finish(home,base,role,q,rec,answer,ticket,data,draft,exposed):
    d=rec['domain']
    raw=None
    if answer is not None:
        create(home/'answers'/(role+'.txt'),answer)
        rec['answer']=tools70.fingerprint(answer)
        try:
            raw=h.build(d,answer)
        except TypeError:
            rec['reason']='INVALID_TYPE'
        except (ValueError,SyntaxError,ArithmeticError,RecursionError):
            rec['reason']='INVALID_GRAMMAR'
    if raw is not None:
        create(home/'candidates'/(role+'.txt'),raw)
        rec.update(source=tools70.fingerprint(raw))
        try:
            vals=h.outputs(d,raw,data['rows'])
        except (ValueError,SyntaxError,ArithmeticError,RecursionError):
            rec['reason']='INVALID_GRAMMAR'
        else:
            seed=oracle(base,d,h.SEEDS[d],exposed,raw)
            before=seed if h.SEEDS[d]==draft else oracle(base,d,draft,exposed,raw)
            proof=dict(seed=seed,draft=before)
            write(home/'checks'/(role+'.json'),proof)
            failed=[i+1 for i,(x,r) in enumerate(zip(vals,data['rows'],strict=True)) if x is not r[-1]]
            rec.update(proof=digest(proof),passed=seed['passed'],lost_seed=seed['lost'],lost_draft=before['lost'],
                       failed=failed,first_fixed=data['failed'][0] not in failed)
            rec['reason']=h.classify(d,draft,raw,proof)
            if rec['reason']=='PASS':
                require(not failed and before['gained']>0 and seed['gained']>0,'nothing repaired')
                h.reopen(q,data)
                files={d+'.py':h.routine(d,raw)}
                verdict=qops.submit(q,role,'repair',ticket,files)
                ticket=None
                rec['reason']='QUEUE_QA'
                if verdict['status']=='PASS' and verdict['baseline']['status']=='FAIL':
                    q.join('integration')
                    rec['reason']='INTEGRATION'
                    if q.snapshot()['state']=='READY_FOR_REVIEW':
                        create(home/'accepted'/(role+'.txt'),raw)
                        rec.update(reason='VERIFIED',outcome='PASS',candidate=digest(files))
    if ticket is not None:
        qops.fail(q,role,'repair',ticket)
    state=q.snapshot()
    write(home/'queues'/role/'events.json',dict(events=state['events']))
    rec.update(queue=state['state'],queue_plan=state['plan_id'],integration=state.get('integration',{}).get('status','NOT_TESTED'))
    print(role,rec['reason'],rec.get('lost_seed'),rec.get('lost_draft'),flush=True)
    return rec



def execute(home,base,spec,prepared,transport):
    require(spec['max_calls']==16 and spec['attempt_limit']==1 and
            spec['domains']==h.DOMAINS and spec['order']==h.ORDER and
            spec['ceilings']==dict(context=4096,seconds=300,generated=512,calls=1,
                                   measurements=32,visible=8,reserved=1),'invalid budget or schedule')
    for folder in FOLDERS:(home/folder).mkdir()
    inputs,routes=prepared
    calls,results=[],{}
    for d in spec['domains']:
        measured,probe,draft=inputs[d]
        exposed=[r[:-2] for r in measured['rows']+[probe]]
        staged={}
        for method in spec['order'][d]:
            role=d+'_'+method
            data=h.packet(d,method,measured,draft)
            q=Queue(home/'queues'/role/'run.db')
            q.create(h.manifest(d,data,probe),cap=1,attempt_limit=1)
            ticket=qops.begin(q,role,'observe')
            qops.handoff(q,role,'observe',ticket,data)
            consumed=h.reopen(q,data)
            ticket=qops.begin(q,role,'repair')
            require(method in h.ARMS and role not in calls and len(calls)<spec['max_calls'],'unauthorized call')
            calls.append(role)
            response,status=transport(role,h.prompt(consumed),consumed,ticket)
            answer,status=h.recognized(response) if status=='OK' else (None,status)
            rec=dict(domain=d,method=method,handoff=digest(consumed),route=digest(routes[d]),outcome='HELD',reason=status)
            staged[role]=(q,rec,answer,ticket,data,draft,exposed)
        for role,params in staged.items():
            results[role]=finish(home,base,role,*params)
    result=dict(plan=digest(spec),routes=digest(routes),calls=calls,results=results)
    write(home/'summary.json',result)
    return result

def collect(home,*,approval):
    base=home.parent/'validation/independent'
    spec=read(home/'plan.json')
    require(digest(spec)==approval,'unapproved plan')
    require(not (home/'lock.json').exists(),'approval already used')
    inputs=prepare(home,base,spec)
    write(home/'lock.json',dict(approval=approval,source=seal(home),started_ns=time.time_ns()))
    result=execute(home,base,spec,inputs,lambda *args:qops.ask(home,*args,live=True,plan=lambda:spec))
    require(read(home/'lock.json')['source']==seal(home),'source changed')
    write(home/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(home):
    base=home.parent/'validation/independent'
    spec=read(home/'plan.json')
    lock=read(home/'lock.json')
    require(lock['approval']==digest(spec) and lock['source']==seal(home),'invalid seal')
    with tempfile.TemporaryDirectory() as tmp:
        output=Path(tmp)
        result=execute(output,base,spec,prepare(home,base,spec),lambda *args:qops.ask(home,*args,plan=lambda:spec))
        require(digest(result)==digest(read(home/'summary.json'))==read(home/'closed.json')['summary'],'invalid closure')
        require(set(result['calls'])=={p.name for p in (home/'calls').iterdir()},'changed calls')
        for folder in set(FOLDERS)-{'queues','calls'}:
            require(trial77.inventory(home/folder)==trial77.inventory(output/folder),'changed '+folder)
    return result

if __name__=='__main__':replay(Path(sys.argv[1]))
