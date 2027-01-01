"""Matched single-shot repairs. Command-line entry only replays offline."""
from pathlib import Path
import subprocess
import tempfile
import time
import sys
import json

from aura import providers, investigation74 as h
from aura.engineering import require, digest
from aura.queue import Queue
from tools.trace66 import read,write,sha,meter_for
from tools.trial70 import create
from tools.trial71 import send

GATE='bc42be91922c7ce6165c1ff625cf93f0aed9b635358c709a78b2a31db86387db'
PRIOR='1adf363005e76ebbf2c2181ba51efccae2ae1050047e27a93aa58e8851dd294b'


def plan():
    return dict(version='0.7.4',order=h.ORDER,arms=h.ARMS,profile=h.CONFIG,names=h.NAMES,contracts=h.CONTRACTS,
                seeds=h.SEEDS,verifier=GATE,prior=PRIOR,attempt_limit=1,max_calls=28,
                inputs=h.INPUTS,options=h.OPTIONS,cause=h.CAUSE,totals=h.TOTALS,
                domains=list(h.NAMES),rules=h.repair72.RULES,
                common=dict(submissions=1,model_calls_max=3,context_per_call=4096,
                            max_public_edits=h.h.LIMIT,shortlist=h.h.SHORTLIST,observations=2,
                            sharing='Charge both diagnoses in full to each AI arm. The shared evidence service uses one public menu per task.',
                            exclusions='AI writer never sees the menu. No model in deterministic repair. No retries or substitutions.'),
                policy=dict(fixed='First two eligible inputs in digest([domain,input]) order.',
                            active='Deduplicate the prediction vectors on the initial unlabeled grid. Maximize disagreeing pairs among current best public matches, then among all five choices, then lowest digest. Update after each label.'),
                heldout='Exclude the union of all public observations and the probe in every arm.',
                primary='Per method compare verified integrated repairs out of four with targeted vs fixed observations.',
                ratings={'T9':'1 to 2 only if an initial wrong diagnosis becomes correct with targeted evidence and leads to a verified model repair missed by fixed observations, with more total successes in that model arm.',
                         'other':'Hold remaining ratings. Bounded diagnosis and no team superiority claim.'})


def oracle(base,domain,new=None,*,inputs=None):
    index=base/'ADMISSION.sha256'
    require(sha(index)==GATE,'wrong verifier')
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


def prepare(home,base,init=False):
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
                and sum(r[-1]!=r[-2] for r in rows)==2 and probe[-1]!=probe[-2],'wrong examples')
        for folder,value in [('public',dict(old_sha256=pin,rows=rows)),('probes',dict(old_sha256=pin,row=probe))]:
            path=home/folder/(domain+'.json')
            if init:
                write(path,value)
            require(digest(read(path))==digest(value),'measurements changed')
        result[domain]=(rows,probe)
    return result


def ask(main,role,body,link,ticket,live=False):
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


def propose(home,domain,policy,arm,examples,diag,pool,call):
    role=domain+'_'+policy+'_'+arm
    rows,probe=examples
    seed=h.SEEDS[domain]
    lane=home/'queues'/role
    lane.mkdir()
    q=Queue(lane/'run.db')
    q.create(h.manifest(domain,rows,probe),cap=1,attempt_limit=1)
    link=dict(domain=domain,public=rows,diagnosis=None if arm=='det' else diag,
              pool=None if arm=='ai' else pool['choices'])
    rec=dict(domain=domain,policy=policy,arm=arm,parent=h.tools70.fingerprint(seed),handoff=digest(link),
             outcome='HELD',reason='UNVERIFIED_DIAGNOSIS',choice=None)
    if arm!='det' and not diag['verified']:
        q.cancel()
        return q,rec,None
    builder,actor='builder-'+role,'worker-'+role
    packet=q.claim(domain,builder,seconds=1800)
    ticket=packet['ticket']
    q.pickup(domain,builder,ticket,actor)
    require(packet['brief']==h.CONTRACTS[domain] and packet['instructions']==h.repair72.RULES
            and packet['files']=={domain+'.py':h.routine(domain,seed)},'wrong assignment')
    menu=None if arm=='ai' else pool
    reply=None
    status='OK'
    if arm!='det':
        body=h.request(domain,arm,rows,answer=diag['answer'],pool=menu)
        reply,status=call(role,body,link,ticket)
        rec['transport']=status
    try:
        require(status=='OK',status)
        raw,choice=h.selected(domain,arm,reply,menu)
    except (TypeError,ValueError,SyntaxError,RecursionError,ArithmeticError):
        rec['reason']='INVALID_PROPOSAL' if status=='OK' else status
        q.fail_build(domain,builder,ticket,'INVALID_PROPOSAL',worker=actor)
        return q,rec,None
    create(home/'candidates'/(role+'.txt'),raw)
    rec.update(choice=choice,source_sha256=h.tools70.fingerprint(raw))
    return q,rec,(ticket,raw)


def close_lane(home,base,exposed,role,q,rec,submission):
    domain=rec['domain']
    if submission is not None:
        ticket,raw=submission
        grade=oracle(base,domain,raw,inputs=exposed)
        write(home/'checks'/(role+'.json'),grade)
        decision=h.decision(domain,raw,grade,exposed)
        rec.update(proof=digest(grade),gained=grade['gained'],lost=grade['lost'],passed=grade['passed'],
                   total=grade['total'],heldout=grade['heldout'],reason=decision)
        if decision!='PASS' or not grade['gained']:
            q.fail_build(domain,'builder-'+role,ticket,'INVALID_PROPOSAL',worker='worker-'+role)
        else:
            files={domain+'.py':h.routine(domain,raw)}
            handle=q.submit(domain,dict(ticket=ticket,files=files),worker='worker-'+role)
            verdict=q.check(domain,'independent-qa',handle)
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


def execute(home,base,inputs,transport):
    for name in ('queues','candidates','checks','accepted','calls','pools','investigations','exposure'):
        (home/name).mkdir()
    calls,diagnoses,results=[],{},{}
    def call(role,*args):
        require(role not in calls and len(calls)<plan()['max_calls'],'call limit')
        calls.append(role)
        return transport(role,*args)
    def diagnose(d,stage,role,rows,probe,prior=None):
        link=dict(domain=d,public=rows,query=probe[:-2],prior=prior)
        if stage=='diagnosis' and not (type(prior) is dict and set(prior)=={'cause','expected'}
               and prior['cause'] in list('ABCD') and type(prior['expected']) is bool):
            answer,status=None,'NO_INITIAL_ANSWER'
        else:
            answer,status=call(role,h.request(d,stage,rows,prior=prior),link,digest(link))
        diag=dict(answer=answer,verified=status=='OK' and h.verified(d,answer,probe),transport=status)
        diagnoses[role]=diag
        print(role,diag['verified'],status,flush=True)
        return diag
    for domain,policies in h.ORDER.items():
        rows,probe=inputs[domain]
        first=diagnose(domain,'initial',domain+'_initial',rows,probe)
        menu=h.generate(domain,rows)
        write(home/'pools'/(domain+'.json'),menu)
        panels={}
        seen=set(map(tuple,h.INPUTS[domain]))
        for policy in policies:
            def measure(x):
                data=oracle(base,domain,inputs=[x])
                require(data['old_sha256']==menu['source'] and len(data['rows'])==1,'wrong observation')
                return data['rows'][0]
            evidence=h.investigate(domain,policy,menu,rows,measure)
            write(home/'investigations'/(domain+'_'+policy+'.json'),evidence)
            panels[policy]=(rows+[s['row'] for s in evidence['steps']],evidence['pool'])
            seen.update(tuple(s['input']) for s in evidence['steps'])
        exposed=[list(x) for x in sorted(seen)]
        write(home/'exposure'/(domain+'.json'),dict(inputs=exposed))
        staged={}
        for policy in policies:
            prefix=domain+'_'+policy
            panel,pool=panels[policy]
            diag=diagnose(domain,'diagnosis',prefix+'_diagnosis',panel,probe,first['answer'])
            for arm in h.ARMS[domain]:
                role=prefix+'_'+arm
                staged[role]=propose(home,domain,policy,arm,(panel,probe),diag,pool,call)
        # No private grades until all six submissions for this assignment are sealed.
        for role,entry in staged.items():
            results[role]=close_lane(home,base,exposed,role,*entry)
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


def replay(main):
    require(digest(plan())==read(main/'lock.json')['approval'],'changed approval')
    base=main.parent/'validation/independent'
    with tempfile.TemporaryDirectory() as tmp:
        home=Path(tmp)
        result=execute(home,base,prepare(main,base),lambda *a:ask(main,*a))
        require(digest(result)==digest(read(main/'summary.json'))==read(main/'closed.json')['summary'],
                'changed result')
        require(set(result['calls'])=={p.name for p in (main/'calls').iterdir()},'unexpected call')
        for name in ('candidates','checks','accepted','pools','investigations','exposure'):
            def inventory(root):
                return {p.name:sha(p) for p in (root/name).iterdir()}
            require(inventory(main)==inventory(home),'changed artifacts')
        return result


if __name__=='__main__':
    replay(Path(sys.argv[1]))
