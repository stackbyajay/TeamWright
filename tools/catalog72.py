"""Offline catalog creation and revalidation, independent of the model service."""
import argparse
import json
from pathlib import Path
import sqlite3

from aura import catalog72 as catalog, repair72 as r, feedback71
from aura.engineering import digest,require
from tools import trial72 as campaign
from tools.trace66 import read,write

PROBES={'burst':[[31,1,8],[31,2,8]],'roundeven':[[25,10,2],[25,10,3]],
        'saturate':[[-15,-1,9,-10],[-15,-1,9,-9]],'coverage':[[103,19,6],[103,19,7]],
        'cycle':[[9,3,2,12],[9,3,3,12]],'clock':[[21,7,1,24],[21,7,10,24]]}


def accepted_queue(main,role,record,raw,pool):
    domain=role.split('_')[0]
    db=main/'queues'/role/'run.db'
    with sqlite3.connect(db.resolve().as_uri()+'?mode=ro&immutable=1',uri=True) as con:
        state=json.loads(con.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
    require(digest(state['plan'])==state['plan_id']==record['queue_plan']==digest(r.manifest(domain,pool)),
            'wrong queue')
    require(state['state']==record['queue']=='READY_FOR_REVIEW' and
            state['integration']['status']==record['integration']=='PASS','unjoined proposal')
    task=state['tasks'][domain]
    files={domain+'.py':r.routine(domain,raw)}
    require(task['state']=='VERIFIED' and task['worker']=='worker-'+role and task['attempt']==1
            and task['proposal']['files']==files and record['candidate']==digest(files)
            and len(task['history'])==1 and task['history'][0]['status']=='PASS'
            and task['history'][0]['candidate']==digest(files)
            and task['history'][0]['baseline']['status']==record['baseline']=='FAIL','wrong source')
    request=read(main/'calls'/role/'request.json')
    require(request['ticket']==task['proposal']['ticket']==task['ticket'],'wrong ticket')
    submitted,status=campaign.ask(main,role,r.payload(role,pool),r.lesson(role,pool),task['ticket'])
    require(status=='OK' and submitted==raw,'wrong provider receipt')


def rebuild(main):
    """Reconstruct trust from both runs and the pinned independent evaluator."""
    base=main.parent/'validation/independent'
    history=campaign.archive(main/'prior')
    pools=campaign.prepare(main,base)
    bank={}
    for role,source in history.items():
        domain=role.split('_')[0]
        norm=feedback71.canonical(domain,source)
        check=campaign.oracle(base,'cycle',norm,norm)
        require(r.decision('cycle',norm,norm,check)=='PASS','prior rule failed')
        report=read(main/'prior'/role/'check.json')
        bank[role]=catalog.entry(domain,source,report,'0.7.1')
    summary=read(main/'summary.json')
    require(digest(summary)==read(main/'closed.json')['summary']
            and summary['plan']==digest(campaign.plan()) and summary['calls']==r.ORDER
            and set(summary['results'])==set(r.ORDER),'campaign changed')
    winners={k for k,v in summary['results'].items() if v['outcome']=='PASS'}
    require({p.name for p in (main/'accepted').iterdir()}=={k+'.txt' for k in winners},
            'candidate set differs')
    for role in sorted(winners):
        domain=role.split('_')[0]
        rec=summary['results'][role]
        seed=r.SEEDS[domain]
        source=(main/'accepted'/(role+'.txt')).read_bytes().decode('ascii')
        require(source==(main/'candidates'/(role+'.txt')).read_bytes().decode('ascii')
                and rec['source_sha256']==r.lang.fingerprint(source)
                and rec['parent']==r.lang.fingerprint(seed) and rec['reason']=='VERIFIED','candidate mismatch')
        accepted_queue(main,role,rec,source,pools[domain])
        fresh=campaign.oracle(base,domain,seed,source)
        proof=read(main/'checks'/(role+'.json'))
        require(digest(proof)==digest(fresh)==rec['proof'] and r.decision(domain,seed,source,proof)=='PASS'
                and proof['gained']>0 and rec['lost']==0,'invalid proof')
        bank[role]=catalog.entry(domain,source,proof,'0.7.2')
    return dict(schema=catalog.SCHEMA,verifier=campaign.GATE,campaign=digest(summary),entries=bank)


def load(main):
    index=read(main/'catalog.json')
    identity=digest(rebuild(main))
    require(digest(index)==identity,'stale catalog, revalidation required')
    return index,identity


def exercise(main):
    index,identity=load(main)
    checks={}
    for domain,pairs in PROBES.items():
        present=any(x['domain']==domain for x in index['entries'].values())
        results=[catalog.lookup(index,identity,domain,args) for args in pairs]
        if present:
            require(all(x['action']=='REUSE' and x['result'] is goal
                        for x,goal in zip(results,(True,False))),'bad reuse')
        else:
            require(all(x['action']=='HOLD' for x in results),'unapproved tool')
        checks[domain]=dict(inputs=pairs,outputs=results)
    return dict(catalog=identity,entries=len(index['entries']),checks=checks,provider_calls=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('evidence',type=Path)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--publish',action='store_true',help='create a new local immutable snapshot')
    mode.add_argument('--lookup',nargs='+',metavar='FIELD',help='contract followed by integer arguments')
    args=parser.parse_args()
    if args.publish:
        write(args.evidence/'catalog.json',rebuild(args.evidence))
        return
    if args.lookup:
        index,identity=load(args.evidence)
        result=catalog.lookup(index,identity,args.lookup[0],list(map(int,args.lookup[1:])))
    else:
        result=exercise(args.evidence)
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
