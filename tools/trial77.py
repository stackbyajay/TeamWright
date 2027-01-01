"""Freeze a matched public-feedback study. The CLI only replays sealed evidence."""
from pathlib import Path
import json
import subprocess
import sys
import tempfile
import time

from aura import providers, selftest77 as h
from aura.engineering import digest, require
from aura.queue import Queue
from tools import trial75 as protocol
from tools.trace66 import read,write,sha
from tools.trial70 import create

GATE='15182ff50cb5961c4de9a5bf68ec738931c1ad646aae944197c37a20b74dd090'
PRIOR='989c85cd1b0fdc7db3c1aff727a6b0447671f400304c77d62332158c89a8d27b'
ARCHIVE='b0ad05e04252c27deb7e4a97cd6e962507caa1475d4e429944037b9787fcba09'
PARENT='577768caffcce9928519f84c72006a834a8cd0f6e651537ec8ef0d17fb1898a1'
PROBES=dict(signmag=[10,8,-2],serpent=[3,2,6,21],chroma=[5,3,27],gate=[-9,3,-6],
            bucket=[4,5,6,2,4],center=[11,3,4],slew=[1,8,2,3],lanes=[7,9,6],planar=[1,2,5,5])
FOLDERS=('queues','calls','observations','drafts','candidates','checks','accepted')


def plan(calibration=True):
    domains=h.FRESH+(list(h.HISTORY) if calibration else [])
    def subset(mapping):
        return {d:mapping[d] for d in domains}
    return dict(version='0.7.7',fresh=h.FRESH,history=h.HISTORY if calibration else {},domains=domains,
                order=subset(h.ORDER),names=subset(h.NAMES),inputs=subset(h.INPUTS),
                probes=subset(PROBES),contracts=subset(h.CONTRACTS),seeds=subset(h.SEEDS),
                totals=subset(h.TOTALS),arms=h.METHODS,verifier=GATE,prior=PRIOR,parent=PARENT,
                archive=ARCHIVE,profile=h.CONFIG,format=h.FORMAT,rules=h.RULES,system=h.SYSTEM,
                max_calls=len(h.FRESH)+3*len(domains),attempt_limit=1,
                ceilings=dict(drafts=1,corrections=1,context=4096,public=8,seconds=300,generated=512),
                eligibility='Same saved first proposal. Only a public mismatch, non-Boolean output or grammar rejection can trigger one correction. Invalid transport or abstention ends the task.',
                feedback=dict(plain='No test report.',exact='First mismatch or grammar error.',
                              hybrid='Mismatch, complete visible outcomes, nearest pass and bounded subexpression values or invalid syntax detail.'),
                primary='Verified solves per six fresh tasks. Carry a public-clean draft to the same checks for every arm. Report fresh rescues and historical outcomes separately.',
                preservation='Reject any new loss against the seed or executable first draft. Require full-domain Boolean correctness, reviewed self-test, queue QA and join.',
                ratings=dict(T9='Advance 1 to 2 only on a verified fresh rescue of an executable, visibly failing model draft missed by plain AND strictly more fresh solves than plain for that feedback method.',
                             other='Hold remaining checkpoints unless evidence is invalidated. Historical replay cannot raise a score.'))


def inventory(path):
    return {str(x.relative_to(path)):sha(x) for x in path.rglob('*') if x.is_file()}


def historical(home,d,rows):
    archive=home/'archive'
    require(digest(inventory(archive))==ARCHIVE and digest(read(archive/'summary.json'))==PARENT
            and read(archive/'closed.json')['summary']==PARENT,'historical campaign drift')
    role=h.HISTORY[d]
    src=archive/role
    public=read(src/'public.json')['rows']
    panel=read(src/'panel.json')
    require(digest(rows)==digest(public+[s['row'] for s in panel['steps']]),'changed calibration inputs')
    reply=read(src/'reply.json')
    answer=providers._decode(providers._content(reply,'ollama'))
    raw,status=h.recognized(answer)
    request=read(src/'request.json')
    meter=read(src/'meter.json')
    require(status=='OK' and request['role']==role and meter['status']=='OK' and
            sha(src/'request.json')==meter['request_sha256'] and sha(src/'reply.json')==meter['reply_sha256']
            and (src/(role+'.txt')).read_bytes()==raw.encode('ascii')
            and read(archive/'summary.json')['results'][role]['source_sha256']==h.tools70.fingerprint(raw)
            and h.observe(d,rows,raw)['status']=='MISMATCH','wrong historical submission')
    return raw


def oracle(base,d,old,new=None):
    gate=base/'ADMISSION.sha256'
    require(sha(gate)==GATE,'wrong independent grader')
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
        blob=subprocess.check_output([sys.executable,'-IBS',str(base/'verify.py'),*args],timeout=120)
    data=providers._decode(blob)
    if new is not None:
        h.verdict(d,old,new,data)
    return data


def prepare(home,base,spec,*,init=False):
    require(digest(spec)==digest(plan(bool(spec['history']))) and digest(read(home/'prior.json'))==PRIOR,
            'changed scope or catalog')
    if init:
        write(home/'plan.json',spec)
        (home/'public').mkdir()
        (home/'probes').mkdir()
    require(digest(read(home/'plan.json'))==digest(spec),'changed plan')
    data={}
    for d in spec['domains']:
        values=oracle(base,d,h.SEEDS[d])
        require(values['old_sha256']==h.tools70.fingerprint(h.SEEDS[d]) and len(values['rows'])==9,
                'wrong seed')
        rows,probe=values['rows'][:8],values['rows'][8]
        panel=h.public_panel(d,rows)
        require(probe[:-2]==PROBES[d] and probe[:-2] not in h.INPUTS[d] and probe[-2] is not probe[-1],
                'private probe must expose seed')
        for kind,value in (('public',panel),('probes',dict(row=probe))):
            target=home/kind/(d+'.json')
            if init:
                write(target,value)
            require(digest(read(target))==digest(value),'altered measurement')
        saved=historical(home,d,rows) if d in h.HISTORY else None
        data[d]=rows,probe,saved
    return data


def seal(home):
    index=home/'run-source.sha256'
    names=set()
    for line in index.read_text().splitlines():
        pin,name=line.split('  ')
        path=(home.parent/name).resolve()
        require(name not in names and path.is_relative_to(home.parent.resolve()) and sha(path)==pin,
                'source changed '+name)
        names.add(name)
    require({'TeamWright/aura/selftest77.py','TeamWright/tools/trial77.py','evidence/plan.json',
             'validation/independent/ADMISSION.sha256'}<=names,'incomplete source identity')
    return sha(index)


def ask(home,spec,role,body,link,ticket,*,live=False):
    return protocol.ask(home,role,body,link,ticket,live=live,plan=lambda:spec)


def grade(base,d,old,new,cache):
    # Share computation only for identical sources and the same reference on the same task.
    key=(d,old,new)
    if key not in cache:
        cache[key]=oracle(base,d,old,new)
    return cache[key]


def resolve(d,raw,first,grade_seed,grade_draft):
    seed=h.verdict(d,h.SEEDS[d],raw,grade_seed)
    if grade_draft is not None:
        draft=h.verdict(d,first,raw,grade_draft)
        require(grade_seed['passed']==grade_draft['passed'] and
                grade_seed['heldout']['passed']==grade_draft['heldout']['passed'],'candidate drift')
        if draft=='REGRESSION':
            return 'REGRESSION'
    return seed


def finish(home,base,role,q,rec,draft,raw,task,cache):
    d=rec['domain']
    if raw is not None:
        current=h.observe(d,rec['rows'],raw)
        create(home/'candidates'/(role+'.txt'),raw)
        rec.update(source=h.tools70.fingerprint(raw),final_test=current)
        if current['status']=='GRAMMAR':
            rec['reason']='INVALID_GRAMMAR'
        else:
            seed_grade=grade(base,d,h.SEEDS[d],raw,cache)
            draft_grade=None
            if draft['status']!='GRAMMAR' and rec['corrected']:
                draft_grade=grade(base,d,draft['draft'],raw,cache)
            proof=dict(seed=seed_grade,draft=draft_grade)
            write(home/'checks'/(role+'.json'),proof)
            rec.update(proof=digest(proof),passed=seed_grade['passed'],lost_seed=seed_grade['lost'],
                       lost_draft=None if draft_grade is None else draft_grade['lost'])
            rec['reason']=resolve(d,raw,draft['draft'],seed_grade,draft_grade)
            if rec['reason']=='PASS':
                require(current['status']=='CLEAN' and seed_grade['gained']>0,'inconsistent grade')
                h.reviewed(q,d,rec['rows'],rec['method'],draft['draft'])
                files={d+'.py':h.routine(d,raw)}
                verdict=protocol.submit(q,role,'repair',task,files)
                rec['reason']='QUEUE_QA'
                if verdict['status']=='PASS' and verdict['baseline']['status']=='FAIL':
                    q.join('integration')
                    rec['reason']='INTEGRATION'
                    if q.snapshot()['state']=='READY_FOR_REVIEW':
                        create(home/'accepted'/(role+'.txt'),raw)
                        rec.update(reason='VERIFIED',outcome='PASS',candidate=verdict['candidate'])
                task=None
    if task is not None:
        protocol.fail(q,role,'repair',task)
    state=q.snapshot()
    write(home/'queues'/role/'events.json',dict(events=state['events']))
    rec.pop('rows')
    rec.update(queue=state['state'],queue_plan=state['plan_id'],
               integration=state.get('integration',{}).get('status','NOT_TESTED'))
    print(role,rec['reason'],rec.get('lost_seed'),rec.get('lost_draft'),flush=True)
    return rec


def execute(home,base,spec,inputs,transport):
    for folder in FOLDERS:
        (home/folder).mkdir()
    calls,firsts,results,cache=[],{},{},{}
    def call(role,body,link,ticket):
        require(role not in calls and len(calls)<spec['max_calls'],'no duplicate calls or overrun')
        calls.append(role)
        response,status=transport(role,body,link,ticket)
        return h.recognized(response) if status=='OK' else (None,status)
    for d in spec['domains']:
        rows,probe,raw=inputs[d]
        panel=h.public_panel(d,rows)
        entries={}
        for a in spec['order'][d]:
            role=d+'_'+a
            q=Queue(home/'queues'/role/'run.db')
            q.create(h.manifest(d,rows,a,probe),cap=1,attempt_limit=1)
            entries[role]=(q,protocol.begin(q,role,'selftest'))
        initial=d+'_initial'
        status='HISTORICAL'
        if raw is None:
            require(d in h.FRESH,'missing historical draft')
            raw,status=call(initial,h.prompt(d,rows),panel,next(iter(entries.values()))[1])
        firsts[d]=dict(origin=status)
        report=None
        if raw is not None:
            create(home/'drafts'/(d+'.txt'),raw)
            report=h.observe(d,rows,raw)
            firsts[d].update(report)
            write(home/'observations'/(d+'.json'),report)
        print(d,'first',status,report['status'] if report else 'HELD',report['failed'] if report else [],flush=True)
        staged={}
        # Gate all correction requests from independently reviewed PUBLIC evidence before grading.
        for role,(q,ticket) in entries.items():
            a=role.split('_')[1]
            rec=dict(domain=d,method=a,rows=rows,outcome='HELD',reason=status,corrected=False)
            if report is None:
                protocol.fail(q,role,'selftest',ticket)
                staged[role]=(q,rec,None,None)
                continue
            verified=protocol.handoff(q,role,'selftest',ticket,dict(report,method=a))
            checked=h.reviewed(q,d,rows,a,raw)
            rec.update(selftest=digest(verified),corrected=checked['eligible'])
            task=protocol.begin(q,role,'repair')
            proposal=raw
            if checked['eligible']:
                link=dict(panel=digest(panel),verified=digest(verified),source=checked['source'])
                proposal,rec['reason']=call(role,h.prompt(d,rows,a,checked),link,task)
            staged[role]=(q,rec,proposal,task)
        if report is not None and report['status']!='GRAMMAR':
            data=grade(base,d,h.SEEDS[d],raw,cache)
            write(home/'checks'/(initial+'.json'),data)
            firsts[d].update(grade=digest(data),passed=data['passed'],total=data['total'])
        for role,(q,rec,proposal,ticket) in staged.items():
            results[role]=finish(home,base,role,q,rec,report,proposal,ticket,cache)
    result=dict(plan=digest(spec),calls=calls,firsts=firsts,results=results)
    write(home/'summary.json',result)
    return result


def collect(home,*,approval):
    base=home.parent/'validation/independent'
    spec=read(home/'plan.json')
    require(digest(spec)==approval,'wrong approved scope')
    inputs=prepare(home,base,spec)
    write(home/'lock.json',dict(approval=approval,source=seal(home),started_ns=time.time_ns()))
    result=execute(home,base,spec,inputs,lambda *args:ask(home,spec,*args,live=True))
    require(read(home/'lock.json')['source']==seal(home),'study inputs changed')
    write(home/'closed.json',dict(summary=digest(result),ended_ns=time.time_ns()))


def replay(home):
    base=home.parent/'validation/independent'
    spec=read(home/'plan.json')
    lock=read(home/'lock.json')
    require(lock['approval']==digest(spec) and lock['source']==seal(home),'invalid lock')
    with tempfile.TemporaryDirectory() as tmp:
        output=Path(tmp)
        result=execute(output,base,spec,prepare(home,base,spec),lambda *args:ask(home,spec,*args))
        require(digest(result)==digest(read(home/'summary.json'))==read(home/'closed.json')['summary'],
                'changed outcome')
        require(set(result['calls'])=={p.name for p in (home/'calls').iterdir()},'wrong calls')
        for folder in set(FOLDERS)-{'queues','calls'}:
            require(inventory(home/folder)==inventory(output/folder),'modified '+folder)
    return result


if __name__=='__main__':
    replay(Path(sys.argv[1]))
