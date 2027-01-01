"""Admit one source per new interface after replay, checking the original queue as well."""
from pathlib import Path
import argparse
import contextlib
import json
import sqlite3
import sys
from aura import evidence79 as h, tools70, providers
from aura.engineering import require,digest
from aura.investigation75 import artifact
from tools import trial79 as trial
from tools.trace66 import read,write
from tools.lookup79 import diagnose, SCHEMA
from tools.catalog78 import PROBES as EARLIER

PROBES={**EARLIER,'pitch':[[11,4,12],[11,4,8]],'elapsed':[[1,5,7,3],[1,5,7,4]],
        'drain':[[2,5,4,4],[2,5,4,1]],'decimate':[[3,1,4,13],[3,1,4,12]],
        'rotate':[[2,3,5,11],[2,3,5,13]],'tiles':[[10,5,5],[10,5,1]]}


def checked(home,key,r,spec,routes):
    d=r['domain']
    method=r['method']
    raw=(home/'accepted'/(key+'.txt')).read_text()
    proof=read(home/'checks'/(key+'.json'))
    draft=spec['drafts'][d]
    require(r['reason']=='VERIFIED' and r['source']==tools70.fingerprint(raw) and
            digest(proof)==r['proof'] and h.classify(d,draft,raw,proof)=='PASS','failed source')
    answer=(home/'answers'/(key+'.txt')).read_text()
    require(h.build(d,answer)==raw and tools70.fingerprint(answer)==r['answer'],'wrong answer')
    public=read(home/'public'/(key+'.json'))
    probe=read(home/'probes'/(d+'.json'))['row']
    measured=read(home/'measurements'/(d+'.json'))
    packet=h.packet(d,method,measured,draft)
    require(digest(packet)==digest(public),'changed panel')
    require(digest(packet)==r['handoff'] and r['route']==digest(routes[d]),'wrong handoff')
    folder=home/'queues'/key
    with contextlib.closing(sqlite3.connect((folder/'run.db').resolve().as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
        state=providers._decode(db.execute('SELECT data FROM mission WHERE id=1').fetchone()[0])
    require(state['state']==r['queue']=='READY_FOR_REVIEW' and
            state['integration']['status']==r['integration']=='PASS','unjoined program')
    require(digest(state['plan'])==state['plan_id']==r['queue_plan']==digest(h.manifest(d,packet,probe)) and
            digest(state['events'])==digest(read(folder/'events.json')['events']),'wrong mission')
    files={}
    for name,job in state['tasks'].items():
        source=job['proposal']['files']
        require(job['state']=='VERIFIED' and job['attempt']==job['checks']==len(job['history'])==1 and
                job['worker']=='worker-'+key+'-'+name and job['history'][0]['reviewer']=='independent-qa' and
                job['history'][0]['status']=='PASS' and job['history'][0]['candidate']==digest(source) and
                job['ticket']==job['proposal']['ticket']==job['history'][0]['ticket'],'unverified task')
        files.update(source)
    final=state['tasks']['repair']
    require(state['tasks']['observe']['proposal']['files']==artifact('observe',packet) and
            final['proposal']['files']=={d+'.py':h.routine(d,raw)} and
            r['candidate']==digest(final['proposal']['files']) and
            state['integration']['candidate']==digest(files),'changed submission')
    req=read(home/'calls'/key/'request.json')
    require(req['ticket']==final['ticket'] and req['handoff']==digest(packet),'stale submission')
    return dict(domain=d,role=key,parameters=h.NAMES[d],contract=h.CONTRACTS[d],source=raw,
                source_sha256=r['source'],version='0.7.9',proof=r['proof'])


def rebuild(home):
    with contextlib.redirect_stdout(sys.stderr):
        result=trial.replay(home)
    spec=read(home/'plan.json')
    routes=read(home/'routes.json')
    entries={}
    for key,r in result['results'].items():
        if r['outcome']!='PASS':continue
        entry=checked(home,key,r,spec,routes)
        d=entry['domain']
        def rank(x):return len(x['source']),x['role']
        if d not in entries or rank(entry)<rank(entries[d]):
            entries[d]=entry
    return dict(schema=SCHEMA,prior=read(home/'prior.json'),entries=entries)


def probes(index,pin):
    checks={}
    for d,pairs in PROBES.items():
        values=[diagnose(index,pin,d,*args) for args in pairs]
        if d not in h.DOMAINS:
            from tools.lookup78 import diagnose as inherited
            prior=[inherited(index['prior'],trial.PRIOR,d,*args) for args in pairs]
            require(digest(values)==digest(prior),'earlier result changed')
        elif d not in index['entries']:
            require(all(v==dict(action='HOLD',reason='MISSING_TOOL') for v in values),'unapproved use')
        else:
            require(all(v.get('result') is want for v,want in zip(values,[True,False],strict=True)),'wrong tool')
        checks[d]=values
    return dict(catalog=pin,checks=checks)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('home',type=Path)
    p.add_argument('--create',action='store_true')
    args=p.parse_args()
    data=rebuild(args.home)
    path=args.home.parent/'reuse/catalog.json'
    if args.create:write(path,data)
    require(digest(data)==digest(read(path)),'changed catalog')
    print(json.dumps(probes(data,digest(data)),indent=2,sort_keys=True))
