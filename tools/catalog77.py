"""Verify original queue joins before retaining one proven implementation per interface."""
from pathlib import Path
import argparse
import contextlib
import json
import sqlite3
import sys
from aura import selftest77 as h, catalog77
from aura.engineering import require,digest
from aura.investigation75 import artifact
from tools import trial77 as trial
from tools.trace66 import read,write
from tools.lookup77 import diagnose
from tools.catalog76 import PROBE_INPUTS as OLDER

PROBES={**OLDER,'signmag':[[33,32,-1],[33,32,-31]],'serpent':[[5,4,8,43],[5,4,8,44]],
        'chroma':[[17,15,399],[17,15,382]],'gate':[[-12,7,-5],[-12,7,-12]],
        'bucket':[[8,12,10,11,10],[8,12,10,11,9]],'center':[[17,4,6],[17,4,10]]}


def accepted(home,key,record):
    d=record['domain']
    a=record['method']
    raw=(home/'accepted'/(key+'.txt')).read_text()
    first=read(home/'observations'/(d+'.json'))
    proof=read(home/'checks'/(key+'.json'))
    rows=read(home/'public'/(d+'.json'))['rows']
    probe=read(home/'probes'/(d+'.json'))['row']
    require(record['reason']=='VERIFIED' and record['source']==h.tools70.fingerprint(raw)
            and digest(proof)==record['proof'] and trial.resolve(d,raw,first['draft'],proof['seed'],proof['draft'])=='PASS',
            'incorrect grade')
    require((proof['draft'] is not None)==(first['status']=='MISMATCH'),'missing draft grade')
    queue=home/'queues'/key
    with contextlib.closing(sqlite3.connect((queue/'run.db').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        state=h.providers._decode(db.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
    require(state['state']==record['queue']=='READY_FOR_REVIEW' and
            state['integration']['status']==record['integration']=='PASS','unjoined program')
    require(digest(state['plan'])==state['plan_id']==record['queue_plan']==digest(h.manifest(d,rows,a,probe))
            and digest(state['events'])==digest(read(queue/'events.json')['events']),'queue drift')
    files={}
    for name,job in state['tasks'].items():
        source=job['proposal']['files']
        require(job['state']=='VERIFIED' and job['attempt']==job['checks']==len(job['history'])==1
                and job['worker']=='worker-'+key+'-'+name and job['history'][0]['reviewer']=='independent-qa'
                and job['history'][0]['status']=='PASS' and job['history'][0]['candidate']==digest(source)
                and job['ticket']==job['proposal']['ticket']==job['history'][0]['ticket'],'unverified task')
        files.update(source)
    checked=dict(h.observe(d,rows,first['draft']),method=a)
    require(digest(checked)==record['selftest'] and
            state['tasks']['selftest']['proposal']['files']==artifact('selftest',checked),'changed predecessor')
    final=state['tasks']['repair']
    require(final['proposal']['files']=={d+'.py':h.routine(d,raw)}
            and record['candidate']==digest(final['proposal']['files'])
            and state['integration']['candidate']==digest(files),'changed implementation')
    if record['corrected']:
        require(read(home/'calls'/key/'request.json')['ticket']==final['ticket'],'stale repair')
    return dict(domain=d,role=key,parameters=h.NAMES[d],contract=h.CONTRACTS[d],source=raw,
                source_sha256=record['source'],version='0.7.7',proof=record['proof'])


def rebuild(home):
    with contextlib.redirect_stdout(sys.stderr):
        result=trial.replay(home)
    entries={}
    previous=read(home/'prior.json')
    for key,row in result['results'].items():
        if row['outcome']!='PASS':
            continue
        item=accepted(home,key,row)
        d=item['domain']
        if d in h.HISTORY and any(v['domain']==d for v in previous['entries'].values()):
            continue
        # Hold all supporting receipts in the study, reuse one passing program per domain.
        def rank(v):
            return len(v['source']),v['role']
        if d not in entries or rank(item)<rank(entries[d]):
            entries[d]=item
    return dict(schema=catalog77.SCHEMA,prior=previous,entries=entries)


def probes(index,pin):
    checks={}
    for d,pairs in PROBES.items():
        values=[diagnose(index,pin,d,*args) for args in pairs]
        if d in ('unknown','roundeven','sequence') or (d in h.NAMES and d!='slew' and d not in index['entries']):
            require(all(x==dict(action='HOLD',reason='MISSING_TOOL') for x in values),'unexpected tool')
        else:
            require(all(v.get('result') is want for v,want in zip(values,[True,False],strict=True)),'wrong result')
        checks[d]=values
    return dict(catalog=pin,checks=checks)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('home',type=Path)
    parser.add_argument('--create',action='store_true')
    args=parser.parse_args()
    data=rebuild(args.home)
    path=args.home.parent/'reuse/catalog.json'
    if args.create:
        write(path,data)
    require(digest(data)==digest(read(path)),'catalog changed')
    print(json.dumps(probes(data,digest(data)),indent=2,sort_keys=True))
