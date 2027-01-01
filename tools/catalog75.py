"""Rebuild the catalog only after reconciling the complete experiment offline."""
import argparse
import contextlib
import json
from pathlib import Path
import sqlite3
import sys

from aura import catalog75 as catalog, investigation75 as h
from aura.engineering import digest,require
from tools import trial75 as trial
from tools.trace66 import read,write
from tools.catalog72 import PROBES
from tools.catalog73 import EXTRA
from tools.trial73 import PRIOR as LEGACY

from tools.catalog74 import NEW
from tools.trial74 import PRIOR as OLDER

CASES={'prescale':[[18,12,2],[18,12,1]],'jitter':[[2,10,8],[1,10,8]],
       'strobe':[[1,15,3,16],[2,15,3,16]],'stride':[[7,10,11,94],[7,10,11,87]]}


def accepted_queue(main,role,record,raw,*,h=h):
    domain=record['domain']
    rows=read(main/'public'/(domain+'.json'))['rows']
    panel=read(main/'investigations'/(domain+'_'+record['policy']+'.json'))
    probe=read(main/'probes'/(domain+'.json'))['row']
    queue=main/'queues'/role
    with contextlib.closing(sqlite3.connect((queue/'run.db').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        state=h.providers._decode(con.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
    require(digest(state['events'])==digest(read(queue/'events.json')['events']),'wrong events')
    require(digest(state['plan'])==state['plan_id']==record['queue_plan']==digest(h.manifest(domain,record['policy'],record['arm'],rows,probe)),
            'wrong queue')
    require(state['state']==record['queue']=='READY_FOR_REVIEW' and
            state['integration']['status']==record['integration']=='PASS','unjoined proposal')
    combined={}
    for name,job in state['tasks'].items():
        require(job['state']=='VERIFIED' and job['worker']=='worker-'+role+'-'+name and job['attempt']==1
                and job['checks']==1 and len(job['history'])==1 and job['history'][0]['status']=='PASS'
                and job['history'][0]['reviewer']=='independent-qa'
                and job['history'][0]['candidate']==digest(job['proposal']['files'])
                and job['ticket']==job['proposal']['ticket']==job['history'][0]['ticket'],'invalid predecessor')
        combined.update(job['proposal']['files'])
    require(digest(combined)==state['integration']['candidate'],'joined source differs')
    require(record['investigation']==digest(panel) and
            state['tasks']['investigate']['proposal']['files']==h.artifact('investigate',panel),'different inquiry')
    if record['arm']!='det':
        key=domain+'_'+record['policy']+'_diagnosis'
        stored=read(main/'summary.json')['diagnoses'][key]
        decision=h.adjudicate(domain,stored['initial'],stored['revision'],panel)
        require(decision['verified'] and digest(decision)==record['diagnosis']
                and state['tasks']['diagnose']['proposal']['files']==h.artifact('diagnose',decision),'different explanation')
    task=state['tasks']['repair']
    files={domain+'.py':h.routine(domain,raw)}
    require(task['state']=='VERIFIED' and task['worker']=='worker-'+role+'-repair' and task['attempt']==1
            and task['proposal']['files']==files and record['candidate']==digest(files)
            and len(task['history'])==1 and task['history'][0]['status']=='PASS'
            and task['history'][0]['candidate']==digest(files)
            and task['history'][0]['baseline']['status']==record['baseline']=='FAIL','wrong source')
    if record['arm']!='det':
        request=read(main/'calls'/role/'request.json')
        require(request['ticket']==task['proposal']['ticket']==task['ticket'],'wrong ticket')


def rebuild(main,*,trial=trial,catalog=catalog):
    with contextlib.redirect_stdout(sys.stderr):
        result=trial.replay(main)
    entries={}
    for key,row in result['results'].items():
        if row['outcome']!='PASS':
            continue
        raw=(main/'accepted'/(key+'.txt')).read_bytes().decode('ascii')
        proof=read(main/'checks'/(key+'.json'))
        require(digest(proof)==row['proof'] and row['source_sha256']==proof['source_sha256'],'wrong proof')
        accepted_queue(main,key,row,raw,h=trial.h)
        exposed=read(main/'exposure'/(row['domain']+'.json'))['inputs']
        entries[key]=catalog.entry(row['domain'],raw,proof,exposed)
    return dict(schema=catalog.SCHEMA,prior=read(main/'prior.json'),entries=entries)


def probes(index,pin):
    checked={}
    for domain,pairs in {**PROBES,**EXTRA,**NEW,**CASES,'unknown':[[1]]}.items():
        results=[catalog.lookup(index,pin,trial.PRIOR,OLDER,LEGACY,domain,args) for args in pairs]
        if domain in ('unknown','roundeven','sequence') or (domain in CASES and
                not any(v['domain']==domain for v in index['entries'].values())):
            require(all(v['action']=='HOLD' for v in results),'unknown rule admitted')
        else:
            require(all(v.get('result') is truth for v,truth in zip(results,(True,False))),'incorrect result')
        checked[domain]=results
    return dict(catalog=pin,checks=checked)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('home',type=Path)
    parser.add_argument('--create',action='store_true')
    args=parser.parse_args()
    home=args.home
    index=rebuild(home)
    pin=digest(index)
    path=home.parent/'reuse/catalog.json'
    if args.create:
        write(path,index)
    stored=read(path)
    require(digest(stored)==pin,'changed bank')
    print(json.dumps(probes(stored,pin),indent=2,sort_keys=True))
