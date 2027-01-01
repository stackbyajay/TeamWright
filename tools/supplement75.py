"""Isolated post-fix check of unspent repair slots. Never rerun a model call."""
from pathlib import Path
import time
import sys
import tempfile
from aura import investigation75 as h, evidence75 as guard
from aura.engineering import require,digest
from tools import trial75 as t
from tools.trace66 import read,write,sha

ORIGINAL='47c8c7981b0c19063ded92d9540208e6df4fb11fbe3a5f96de586e0960ec2a90'
CHECK='468cb3897c9c38df5c84352e6eaea79ba1366f6fee64ecb3b7188538e256e7b5'


def scope(main):
    require(sha(main/'summary.json')==ORIGINAL and sha(main/'retention.json')==CHECK,'changed primary trial')
    original=read(main/'summary.json')
    require(digest(original)==read(main/'closed.json')['summary'] and original['plan']==digest(t.plan()),'unsealed primary')
    decisions=read(main/'retention.json')['decisions']
    ordered={}
    for d in h.NAMES:
        for p in h.ORDER[d]:
            prefix=d+'_'+p
            record=decisions[prefix]
            for a in h.ARMS[d]:
                if a not in record['handoffs']:
                    continue
                role=prefix+'_'+a
                require(a in ('ai','hybrid') and role not in original['calls'] and not (main/'calls'/role).exists()
                        and original['results'][role]['reason']=='UNVERIFIED_DIAGNOSIS'
                        and not record['live_verified'] and record['replay_status']=='CONFIRMED','spent or ineligible')
                ordered[role]=record['handoffs'][a]
    require(len(ordered)==12 and len(ordered)+len(original['calls'])<=t.plan()['max_calls'],'allowance exceeded')
    return dict(primary=ORIGINAL,offline=CHECK,order=list(ordered),prompts=ordered,
                purpose='Unspent first repairs only. No new diagnoses, labels, retries or primary credit.')


def run(home,main,transport):
    plan=scope(main)
    base=main.parent/'validation/independent'
    data=t.prepare(main,base)
    original=read(main/'summary.json')
    for root in ('calls','queues','candidates','checks','accepted'):
        (home/root).mkdir()
    calls=[]
    staged={}
    for role in plan['order']:
        d,p,a=role.split('_')
        prefix=d+'_'+p
        rows,probe=data[d]
        q,rec,ticket=t.new_lane(home,d,p,a,rows,probe)
        panel=read(main/'investigations'/(prefix+'.json'))
        require(digest(panel)==original['results'][role]['investigation'],'changed query history')
        t.handoff(q,role,'investigate',ticket,panel)
        diag=original['diagnoses'][prefix+'_diagnosis']
        check_ticket=t.begin(q,role,'diagnose')
        resolved=guard.record(q,d,diag['initial'],diag['revision'])
        require(resolved['status']=='CONFIRMED' and resolved['effective']==diag['initial'],'not a retained answer')
        t.handoff(q,role,'diagnose',check_ticket,resolved)
        ticket=t.begin(q,role,'repair')
        body=guard.repair_request(q,d,a,rows)
        require(digest(h.providers._decode(body))==plan['prompts'][role] and role not in calls,'changed payload')
        link=dict(supplement=digest(plan),domain=d,public=rows,investigation=digest(panel),diagnosis=resolved)
        rec.update(investigation=digest(panel),diagnosis=digest(resolved),handoff=digest(link))
        calls.append(role)
        reply,status=transport(role,body,link,ticket)
        rec['transport']=status
        submission=None
        try:
            require(status=='OK',status)
            raw,choice=h.select(d,a,reply,panel)
        except (ValueError,TypeError,RecursionError,SyntaxError,ArithmeticError):
            rec['reason']='INVALID_PROPOSAL' if status=='OK' else status
            t.fail(q,role,'repair',ticket)
        else:
            t.create(home/'candidates'/(role+'.txt'),raw)
            rec.update(choice=choice,source_sha256=h.tools70.fingerprint(raw))
            submission=ticket,raw
        staged[role]=q,rec,submission
        print(role,status,flush=True)
    results={}
    for role,entry in staged.items():
        d=role.split('_')[0]
        exposed=read(main/'exposure'/(d+'.json'))['inputs']
        results[role]=t.close_lane(home,base,exposed,role,*entry)
    result=dict(plan=digest(plan),calls=calls,results=results)
    write(home/'summary.json',result)
    return result


def collect(home,*,approval):
    main=home.parent/'evidence'
    plan=scope(main)
    require(approval==digest(plan)==digest(read(home/'plan.json')),'scope')
    write(home/'lock.json',dict(approval=approval,started_ns=time.time_ns()))
    record=run(home,main,lambda *a:t.ask(home,*a,live=True))
    write(home/'closed.json',dict(summary=digest(record),ended_ns=time.time_ns()))


def replay(home):
    main=home.parent/'evidence'
    require(digest(scope(main))==digest(read(home/'plan.json'))==read(home/'lock.json')['approval'],'scope')
    with tempfile.TemporaryDirectory() as tmp:
        fresh=Path(tmp)
        result=run(fresh,main,lambda *a:t.ask(home,*a))
        require(digest(result)==digest(read(home/'summary.json'))==read(home/'closed.json')['summary'],'trial drift')
        require(set(result['calls'])=={p.name for p in (home/'calls').iterdir()},'additional calls')
        for name in ('candidates','checks','accepted'):
            def files(root):
                return {p.name:sha(p) for p in (root/name).iterdir()}
            require(files(home)==files(fresh),'changed artifacts')
    return result


if __name__=='__main__':
    replay(Path(sys.argv[1]))
