"""Matched single-shot repairs. Command-line entry only replays offline."""
from pathlib import Path
import subprocess
import tempfile
import time
import sys
import json

from aura import providers, investigation75 as h
from aura.engineering import require, digest
from aura.queue import Queue
from tools.trace66 import read,write,sha,meter_for
from tools.trial70 import create
from tools.trial71 import send

GATE='464315860b188cc205b5663d9b3af63f7dbbd18934aa7b5da19bfa73aa8b2a89'
PRIOR='b5954ac9a81ae49536d486dc9f137091cf2b037354aad2fa523d4654ac2b4e2c'


def plan():
    return dict(version='0.7.5',order=h.ORDER,arms=h.ARMS,profile=h.CONFIG,names=h.NAMES,contracts=h.CONTRACTS,
                seeds=h.SEEDS,verifier=GATE,prior=PRIOR,attempt_limit=1,max_calls=28,
                inputs=h.INPUTS,alternatives=h.ALTERNATIVES,descriptions=h.DESCRIPTIONS,correct=h.CORRECT,
                totals=h.TOTALS,domains=list(h.NAMES),rules=h.repair72.RULES,
                common=dict(submissions=1,model_calls_max=3,context_per_call=4096,shortlist=4,observations=2,
                    sharing='Charge the first choice to four model lanes and the revised diagnosis to both in its policy.',
                    exclusions='Writer never sees sources of alternatives. No model in deterministic repair. No retries.'),
                policy=dict(fixed='First two eligible inputs in digest([domain,input]) order.',
                    active='Maximize previously unseparated pairs of leaders. Stop with no gain. Lowest digest breaks ties.',
                    rank='Most matches, shortest source, letter.',revision='Cited row refutes old, supports new, all rows fit. Otherwise keep old. Invalid response holds.'),
                heldout='Exclude union of measured inputs and reserved probe from all arms.',
                primary='Verified integrated repairs per four deliberately ambiguous tasks with an incorrect initial winner.',
                ratings={'T9':'1 to 2 only if a cited active correction of an initially wrong choice yields a verified repair missed by fixed and improves total successes for that AI method.',
                         'other':'Hold remaining scores. Queue integration is bounded and lacks a live multi-project team.'})


def oracle(base,domain,new=None,*,inputs=None,h=h,gate=GATE):
    index=base/'ADMISSION.sha256'
    require(sha(index)==gate,'wrong verifier')
    for line in index.read_text().splitlines():
        sig,name=line.split()
        require(sha(base/name)==sig,'verifier changed')
    with tempfile.TemporaryDirectory() as tmp:
        a,b,c=[Path(tmp)/p for p in ('old.txt','new.txt','exposed.json')]
        create(a,h.SEEDS[domain])
        create(c,json.dumps(h.INPUTS[domain] if inputs is None else inputs))
        args=['rows',domain,str(a),str(c)]
        if new is not None:
            create(b,new)
            args=[domain,str(a),str(b),str(c)]
        blob=subprocess.check_output([sys.executable,'-IBS',str(base/'verify.py'),*args],timeout=100)
    record=providers._decode(blob)
    if new is not None:
        h.decision(domain,new,record,inputs)
    return record


def prepare(home,base,init=False,*,study=None):
    if study is None:
        study = sys.modules[__name__]
    h,plan,oracle,PRIOR = study.h,study.plan,study.oracle,study.PRIOR
    require(digest(read(home/'prior.json'))==PRIOR,'wrong historical bank')
    if init:
        write(home/'plan.json',plan())
        for folder in ('public','probes'):
            (home/folder).mkdir()
    require(digest(read(home/'plan.json'))==digest(plan()),'changed scope')
    result={}
    for domain,seed in h.SEEDS.items():
        data=oracle(base,domain)
        pin=h.tools70.fingerprint(seed)
        require(pin==data['old_sha256'] and len(data['rows'])==7,'bad seed')
        rows,probe=data['rows'][:6],data['rows'][-1]
        require(digest([r[:-2] for r in rows+[probe]])==digest(h.INPUTS[domain]),'wrong panel')
        require(h.outputs(domain,seed,rows+[probe])==[r[-2] for r in rows+[probe]]
                and 0<sum(r[-1]!=r[-2] for r in rows)<6 and probe[-1]!=probe[-2],'wrong examples')
        require(set(h.scores(domain,rows).values())=={6} and
                study.challenge(domain,rows),'wrong challenge')
        for folder,value in [('public',dict(old_sha256=pin,rows=rows)),('probes',dict(old_sha256=pin,row=probe))]:
            path=home/folder/(domain+'.json')
            if init:
                write(path,value)
            require(digest(read(path))==digest(value),'measurements changed')
        result[domain]=(rows,probe)
    return result


def challenge(domain,rows):
    return h.rank(domain,h.scores(domain,rows))!=h.CORRECT[domain]


def ask(main,role,body,link,ticket,live=False,*,plan=plan):
    folder=main/'calls'/role
    record=dict(role=role,plan=digest(plan()),request=providers._decode(body),profile=h.CONFIG,
                handoff=digest(link))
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
    require(digest({k:meter[k] for k in meter_for(reply)})==digest(meter_for(reply)),'meter changed')
    try:
        return providers._decode(providers._content(reply,'ollama')),'OK'
    except (ValueError,TypeError,AttributeError,RecursionError):
        return None,'INVALID_RESPONSE'


def begin(q,role,job):
    actor='worker-'+role+'-'+job
    builder='builder-'+role+'-'+job
    task=q.claim(job,builder,seconds=1800)
    q.pickup(job,builder,task['ticket'],actor)
    return task['ticket']


def fail(q,role,job,ticket):
    q.fail_build(job,'builder-'+role+'-'+job,ticket,'INVALID_PROPOSAL',worker='worker-'+role+'-'+job)


def submit(q,role,job,ticket,files):
    handle=q.submit(job,dict(ticket=ticket,files=files),worker='worker-'+role+'-'+job)
    return q.check(job,'independent-qa',handle)


def handoff(q,role,job,ticket,data):
    verdict=submit(q,role,job,ticket,h.artifact(job,data))
    require(verdict['baseline']['status']=='FAIL' and verdict['status']=='PASS','record verification failed')
    record=h.verified_record(q,job)
    require(digest(data)==digest(record),'record drift')
    return record


def new_lane(home,d,p,a,rows,probe,*,h=h):
    role=d+'_'+p+'_'+a
    q=Queue(home/'queues'/role/'run.db')
    q.create(h.manifest(d,p,a,rows,probe),cap=1,attempt_limit=1)
    rec=dict(domain=d,policy=p,arm=a,parent=h.tools70.fingerprint(h.SEEDS[d]),
             outcome='HELD',reason='UNVERIFIED_DIAGNOSIS',choice=None)
    return q,rec,begin(q,role,'investigate')


def draft(home,role,q,rec,rows,call,*,h=h):
    d,a=rec['domain'],rec['arm']
    panel=h.verified_record(q,'investigate')
    diag=None if a=='det' else h.verified_record(q,'diagnose')
    if diag is not None:
        require(diag['verified'] and digest(diag)==digest(h.adjudicate(d,diag['initial'],diag['revision'],panel)),
                'diagnosis or cited observation changed')
    ticket=begin(q,role,'repair')
    link=dict(domain=d,public=rows,investigation=digest(panel),diagnosis=diag)
    rec['handoff']=digest(link)
    reply=None
    status='OK'
    if a!='det':
        body=h.request(d,a,rows,panel=panel,decision=diag)
        reply,status=call(role,body,link,ticket)
        rec['transport']=status
    try:
        require(status=='OK',status)
        raw,choice=h.select(d,a,reply,panel)
    except (ValueError,TypeError,SyntaxError,ArithmeticError,RecursionError):
        rec['reason']=status if status!='OK' else 'INVALID_PROPOSAL'
        fail(q,role,'repair',ticket)
        return None
    if raw is None:
        require(choice=='ABSTAIN' and a!='det','empty proposal')
        rec.update(choice=choice,reason='ABSTAINED')
        fail(q,role,'repair',ticket)
        return None
    create(home/'candidates'/(role+'.txt'),raw)
    rec.update(choice=choice,source_sha256=h.tools70.fingerprint(raw))
    return ticket,raw


def close_lane(home,base,exposed,role,q,rec,submission,*,h=h,oracle=oracle):
    d=rec['domain']
    if submission is not None:
        ticket,raw=submission
        grade=oracle(base,d,raw,inputs=exposed)
        write(home/'checks'/(role+'.json'),grade)
        decision=h.decision(d,raw,grade,exposed)
        rec.update(proof=digest(grade),gained=grade['gained'],lost=grade['lost'],passed=grade['passed'],
                   total=grade['total'],heldout=grade['heldout'],reason=decision)
        if decision!='PASS' or not grade['gained']:
            fail(q,role,'repair',ticket)
        else:
            files={d+'.py':h.routine(d,raw)}
            verdict=submit(q,role,'repair',ticket,files)
            rec.update(candidate=verdict['candidate'],baseline=verdict['baseline']['status'])
            rec['reason']='QUEUE_CHECK'
            if verdict['status']=='PASS' and rec['baseline']=='FAIL':
                q.join('integration')
                rec['reason']='INTEGRATION'
                if q.snapshot()['state']=='READY_FOR_REVIEW':
                    create(home/'accepted'/(role+'.txt'),raw)
                    rec.update(outcome='PASS',reason='VERIFIED')
    state=q.snapshot()
    write(home/'queues'/role/'events.json',dict(events=state['events']))
    rec.update(queue=state['state'],queue_plan=state['plan_id'],
               integration=state.get('integration',{}).get('status','NOT_TESTED'))
    print(role,rec['reason'],rec.get('gained'),rec.get('lost'),flush=True)
    return rec


def execute(home,base,inputs,transport,*,study=None):
    """One shared queue and call protocol. A study supplies contracts, grading and policy."""
    if study is None:
        study = sys.modules[__name__]
    h,plan,oracle = study.h,study.plan,study.oracle
    for name in ('queues','candidates','checks','accepted','calls','investigations','exposure'):
        (home/name).mkdir()
    calls,diagnoses,results=[],{},{}
    def call(role,*args):
        require(role not in calls and len(calls)<plan()['max_calls'],'call limit')
        calls.append(role)
        return transport(role,*args)
    for d,policies in h.ORDER.items():
        rows,probe=inputs[d]
        arms=h.ARMS[d]
        lead=next(a for a in arms if a!='det')
        entries={d+'_'+p+'_'+a:new_lane(home,d,p,a,rows,probe,h=h) for p in policies for a in arms}
        owner=d+'_'+policies[0]+'_'+lead
        initial,status=call(d+'_initial',h.request(d,'initial',rows),dict(domain=d,public=rows),entries[owner][2])
        usable=(status=='OK' and type(initial) is dict and set(initial)=={'choice'} and initial['choice'] in list('ABCD'))
        first=initial['choice'] if usable else None
        diagnoses[d+'_initial']=dict(answer=initial,verified=first==h.CORRECT[d],transport=status)
        print(d,'initial',first,status,flush=True)
        seen=set(map(tuple,h.INPUTS[d]))
        staged={}
        for p in policies:
            prefix=d+'_'+p
            def measure(x):
                data=oracle(base,d,inputs=[x])
                require(data['old_sha256']==h.tools70.fingerprint(h.SEEDS[d]) and len(data['rows'])==1,'wrong instrument')
                return data['rows'][0]
            panel=h.investigate(d,p,rows,measure)
            write(home/'investigations'/(prefix+'.json'),panel)
            seen.update(tuple(s['input']) for s in panel['steps'])
            jobs={}
            for a in arms:
                role=prefix+'_'+a
                q,rec,ticket=entries[role]
                evidence=handoff(q,role,'investigate',ticket,panel)
                rec['investigation']=digest(evidence)
                if a!='det':
                    jobs[a]=begin(q,role,'diagnose')
            verified=h.verified_record(entries[prefix+'_'+lead][0],'investigate')
            if usable:
                body=h.request(d,'diagnosis',rows,panel=verified,prior=first)
                link=dict(domain=d,public=rows,investigation=digest(verified),prior=first)
                revision,status=call(prefix+'_diagnosis',body,link,jobs[lead])
                diag=h.adjudicate(d,first,revision,verified)
            else:
                status='NO_INITIAL_ANSWER'
                diag=dict(initial=None,revision=None,effective=None,status=status,verified=False,proof=None)
            diagnoses[prefix+'_diagnosis']=dict(diag,transport=status)
            print(prefix,len(panel['steps']),diag['status'],diag['verified'],flush=True)
            for a in arms:
                role=prefix+'_'+a
                q,rec,_=entries[role]
                if a!='det':
                    rec['diagnosis']=digest(diag)
                    if not diag['verified']:
                        fail(q,role,'diagnose',jobs[a])
                        staged[role]=(q,rec,None)
                        continue
                    handoff(q,role,'diagnose',jobs[a],diag)
                staged[role]=(q,rec,draft(home,role,q,rec,rows,call,h=h))
        exposed=[list(x) for x in sorted(seen)]
        write(home/'exposure'/(d+'.json'),dict(inputs=exposed))
        for role,entry in staged.items():
            results[role]=close_lane(home,base,exposed,role,*entry,h=h,oracle=oracle)
    summary=dict(plan=digest(plan()),calls=calls,diagnoses=diagnoses,results=results)
    write(home/'summary.json',summary)
    return summary


def collect(main,*,approval):
    require(approval==digest(plan()),'wrong approval')
    base=main.parent/'validation/independent'
    inputs=prepare(main,base)
    write(main/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    result=execute(main,base,inputs,lambda *a:ask(main,*a,live=True))
    write(main/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(main,*,study=None):
    if study is None:
        study = sys.modules[__name__]
    plan,prepare,ask = study.plan,study.prepare,study.ask
    require(digest(plan())==read(main/'lock.json')['approval'],'changed approval')
    base=main.parent/'validation/independent'
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp)
        result=execute(home,base,prepare(main,base),lambda *a:ask(main,*a),study=study)
        require(digest(result)==digest(read(main/'summary.json'))==read(main/'closed.json')['summary'],
                'changed result')
        require(set(result['calls'])=={p.name for p in (main/'calls').iterdir()},'unexpected call')
        for name in ('candidates','checks','accepted','investigations','exposure'):
            def inventory(root):
                return {p.name:sha(p) for p in (root/name).iterdir()}
            require(inventory(main)==inventory(home),'changed artifacts')
        return result


if __name__=='__main__':
    replay(Path(sys.argv[1]))
