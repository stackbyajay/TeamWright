"""One locked local attempt per arm. CLI access is restricted to offline replay."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time
from aura import providers, catalog78, reconstruct78 as h, tools70
from aura.engineering import digest,require
from aura.queue import Queue
from tools import trial75 as qops, trial77
from tools.trace66 import read,write,sha
from tools.trial70 import create

GATE='c7da1775013e618edd81991a2dccf2a684f57831ef81f34b9c213e0cb31f9489'
PRIOR='41b6b5ccde63789feb4ff58dc90807489a278be650c8ecead7e05090dc125ce7'
PARENT='a2b3e1a3dfc8a2710a9744851c798d04dd248e2a748178ee3d9c17667c67bdaf'
ARCHIVE='7ab68c8fddb88921797fc4f60b4e2ca930f44a195765b16e43c6ab2d728db1c0'
FOLDERS=('queues','calls','candidates','checks','accepted')
PROBES={**h.PROBES,**{d:trial77.PROBES[d] for d in h.HISTORY+h.REUSE}}


def plan(home):
    folder=home/'archive'
    require(digest(trial77.inventory(folder))==ARCHIVE and
            digest(read(folder/'summary.json'))==read(folder/'closed.json')['summary']==PARENT
            and digest(read(folder/'architecture.json'))==digest(read(home/'architecture-base.json')),
            'changed parent')
    bank=read(home/'prior.json')
    require(digest(bank)==PRIOR,'changed catalog')
    archive=read(folder/'summary.json')
    drafts=dict(h.SEEDS)
    for d in h.HISTORY+['slew','bucket']:
        raw=(folder/'drafts'/(d+'.txt')).read_text()
        record=archive['firsts'][d]
        require(record['draft']==raw and tools70.fingerprint(raw)==record['source'],'wrong original')
        if d=='bucket':
            require(record['status']=='GRAMMAR' and not catalog78.search(bank,PRIOR,d,h.prior.NAMES[d]),'wrong held failure')
        else:
            require(record['status']=='MISMATCH','not a failed draft')
            drafts[d]=raw
    return dict(version='0.7.8',domains=h.DOMAINS,fresh=h.FRESH,history=h.HISTORY,reuse=h.REUSE,
                arms=h.ARMS,order=h.ORDER,contracts=h.CONTRACTS,names=h.NAMES,seeds=h.SEEDS,drafts=drafts,
                inputs=h.INPUTS,probes=PROBES,totals=h.TOTALS,system=h.SYSTEM,format=h.FORMAT,rules=h.RULES,
                verifier=GATE,prior=PRIOR,parent=PARENT,archive=ARCHIVE,profile=h.CONFIG,
                max_calls=24,attempt_limit=1,ceilings=dict(context=4096,seconds=300,generated=512,calls=1),
                isolation='Two independent one-turn chats. Only visible has a faulty expression line.',
                scoring='Report all six fresh cases and six archived cases separately. Accept only a verified integration and zero losses.',
                ratings=dict(T9='1 to 2 only if blind wins more fresh tasks and has a blind-only fresh win and a blind-only historical recovery. No other changes.'))


def oracle(base,d,old,new=None):
    gate=base/'ADMISSION.sha256'
    require(sha(gate)==GATE,'wrong grader')
    for line in gate.read_text().splitlines():
        key,name=line.split()
        require(sha(base/name)==key,'changed independent file')
    with tempfile.TemporaryDirectory() as tmp:
        seed,candidate,inputs=[Path(tmp)/n for n in ('seed','candidate','exposure')]
        create(seed,old)
        create(inputs,json.dumps(h.INPUTS[d]+[PROBES[d]]))
        args=['rows',d,str(seed),str(inputs)]
        if new is not None:
            create(candidate,new)
            args=[d,str(seed),str(candidate),str(inputs)]
        data=providers._decode(subprocess.check_output([sys.executable,'-IBS',str(base/'verify.py'),*args],timeout=120))
    if new is not None:
        h.grade(d,old,new,data)
    return data


def prepare(home,base,spec,*,init=False):
    require(digest(spec)==digest(plan(home)),'scope drift')
    if init:
        write(home/'plan.json',spec)
        (home/'public').mkdir()
        (home/'probes').mkdir()
    require(digest(read(home/'plan.json'))==digest(spec),'changed plan')
    bank=read(home/'prior.json')
    routes={'bucket':dict(action='HOLD_INVALID_DRAFT',bank=PRIOR,source=sha(home/'archive/drafts/bucket.txt'))}
    inputs={}
    for d in spec['domains']:
        draft=spec['drafts'][d]
        observed=oracle(base,d,draft)
        require(observed['old_sha256']==tools70.fingerprint(draft) and len(observed['rows'])==9,'measurement drift')
        public=h.panel(d,observed['rows'][:8])
        probe=observed['rows'][8]
        require(probe[:-2]==PROBES[d] and probe[:-2] not in h.INPUTS[d] and probe[-1] is True,'wrong probe')
        require(h.outputs(d,draft,observed['rows'])==[r[-2] for r in observed['rows']],'reproduction failed')
        if d in h.FRESH:
            require(probe[-2] is False,'probe must catch fresh fault')
        else:
            src=home/'archive'
            old=read(src/'public'/(d+'.json'))['rows']+[read(src/'probes'/(d+'.json'))['row']]
            require([r[:-2]+r[-1:] for r in old]==[r[:-2]+r[-1:] for r in observed['rows']],'archived observations drifted')
        for folder,data in [('public',public),('probes',dict(row=probe))]:
            path=home/folder/(d+'.json')
            if init:write(path,data)
            require(digest(data)==digest(read(path)),'altered inputs')
        route,selected=catalog78.route(bank,PRIOR,d,h.NAMES[d],h.CONTRACTS[d],
                                        lambda raw:oracle(base,d,h.SEEDS[d],raw))
        require((selected is not None)==(d in h.REUSE),'tool availability changes approved comparison')
        routes[d]=route
        inputs[d]=(public,probe,draft,route,selected)
    if init:write(home/'routes.json',routes)
    require(digest(read(home/'routes.json'))==digest(routes),'changed dispatch')
    return inputs,routes


def seal(home):
    path=home/'run-source.sha256'
    index={}
    for row in path.read_text().splitlines():
        pin,name=row.split('  ')
        item=(home.parent/name).resolve()
        require(name not in index and item.is_relative_to(home.parent.resolve()) and
                sha(item)==pin,'source drift '+name)
        index[name]=pin
    require({'TeamWright/aura/reconstruct78.py','TeamWright/aura/catalog78.py','TeamWright/tools/trial78.py',
             'evidence/plan.json','evidence/routes.json','evidence/prior.json','validation/independent/ADMISSION.sha256'}<=index.keys(),'missing input')
    return sha(path)


def finish(home,base,role,q,rec,raw,ticket,data,draft):
    d=rec['domain']
    if raw is not None:
        create(home/'candidates'/(role+'.txt'),raw)
        rec.update(source=tools70.fingerprint(raw))
        try:
            vals=h.outputs(d,raw,data['rows'])
        except (ValueError,SyntaxError,ArithmeticError,RecursionError):
            rec['reason']='INVALID_GRAMMAR'
        else:
            seed=oracle(base,d,h.SEEDS[d],raw)
            before=seed if h.SEEDS[d]==draft else oracle(base,d,draft,raw)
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
    for folder in FOLDERS:(home/folder).mkdir()
    inputs,routes=prepared
    calls,results=[],{}
    for d in spec['domains']:
        public,probe,draft,route,selected=inputs[d]
        staged={}
        for method in spec['order'][d]:
            role=d+'_'+method
            data=h.packet(d,public,method,draft,route)
            q=Queue(home/'queues'/role/'run.db')
            q.create(h.manifest(d,data,probe),cap=1,attempt_limit=1)
            ticket=qops.begin(q,role,'observe')
            qops.handoff(q,role,'observe',ticket,data)
            consumed=h.reopen(q,data)
            ticket=qops.begin(q,role,'repair')
            if selected is None:
                require(method in h.ARMS and role not in calls and len(calls)<spec['max_calls'],'unauthorized call')
                calls.append(role)
                response,status=transport(role,h.prompt(consumed),consumed,ticket)
                raw,status=h.prior.recognized(response) if status=='OK' else (None,status)
            else:
                require(method=='reuse' and tools70.fingerprint(selected)==route['source'],'different reuse')
                raw,status=selected,'REUSE'
            rec=dict(domain=d,method=method,handoff=digest(consumed),route=digest(route),outcome='HELD',reason=status)
            staged[role]=(q,rec,raw,ticket,data,draft)
        for role,params in staged.items():
            results[role]=finish(home,base,role,*params)
    result=dict(plan=digest(spec),routes=digest(routes),calls=calls,results=results)
    write(home/'summary.json',result)
    return result


def collect(home,*,approval):
    base=home.parent/'validation/independent'
    spec=read(home/'plan.json')
    require(digest(spec)==approval,'unapproved plan')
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
