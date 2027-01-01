"""Rebuild the catalog only after reconciling the complete experiment offline."""
import argparse
import contextlib
import json
from pathlib import Path
import sqlite3
import sys

from aura import catalog74 as catalog, investigation74 as h
from aura.engineering import digest,require
from tools import trial74 as trial
from tools.trace66 import read,write
from tools.catalog72 import PROBES
from tools.catalog73 import EXTRA
from tools.trial73 import PRIOR as LEGACY

NEW={'tail':[[64,8,8],[64,8,0]],'unpack':[[16,32,-16],[16,32,0]],
     'grant':[[0,23,24],[0,24,24]],'scan':[[45,24,1],[45,24,2]]}


def accepted_queue(main,role,record,raw):
    domain=record['domain']
    rows=read(main/'public'/(domain+'.json'))['rows']
    panel=read(main/'investigations'/(domain+'_'+record['policy']+'.json'))
    rows=rows+[s['row'] for s in panel['steps']]
    probe=read(main/'probes'/(domain+'.json'))['row']
    queue=main/'queues'/role
    with contextlib.closing(sqlite3.connect((queue/'run.db').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as con:
        state=h.providers._decode(con.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
    require(digest(state['events'])==digest(read(queue/'events.json')['events']),'wrong events')
    require(digest(state['plan'])==state['plan_id']==record['queue_plan']==digest(h.manifest(domain,rows,probe)),
            'wrong queue')
    require(state['state']==record['queue']=='READY_FOR_REVIEW' and
            state['integration']['status']==record['integration']=='PASS','unjoined proposal')
    task=state['tasks'][domain]
    files={domain+'.py':h.routine(domain,raw)}
    require(task['state']=='VERIFIED' and task['worker']=='worker-'+role and task['attempt']==1
            and task['proposal']['files']==files and record['candidate']==digest(files)
            and len(task['history'])==1 and task['history'][0]['status']=='PASS'
            and task['history'][0]['candidate']==digest(files)
            and task['history'][0]['baseline']['status']==record['baseline']=='FAIL','wrong source')
    if record['arm']!='det':
        request=read(main/'calls'/role/'request.json')
        require(request['ticket']==task['proposal']['ticket']==task['ticket'],'wrong ticket')


def rebuild(main):
    with contextlib.redirect_stdout(sys.stderr):
        result=trial.replay(main)
    entries={}
    for key,row in result['results'].items():
        if row['outcome']!='PASS':
            continue
        raw=(main/'accepted'/(key+'.txt')).read_bytes().decode('ascii')
        proof=read(main/'checks'/(key+'.json'))
        require(digest(proof)==row['proof'] and row['source_sha256']==proof['source_sha256'],'wrong proof')
        accepted_queue(main,key,row,raw)
        exposed=read(main/'exposure'/(row['domain']+'.json'))['inputs']
        entries[key]=catalog.entry(row['domain'],raw,proof,exposed)
    return dict(schema=catalog.SCHEMA,prior=read(main/'prior.json'),entries=entries)


def probes(index,pin):
    checked={}
    for domain,pairs in {**PROBES,**EXTRA,**NEW,'unknown':[[1]]}.items():
        results=[catalog.lookup(index,pin,trial.PRIOR,LEGACY,domain,args) for args in pairs]
        if domain in ('unknown','roundeven','sequence') or (domain in NEW and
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
