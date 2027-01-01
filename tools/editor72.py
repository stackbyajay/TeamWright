"""Separate, post-trial local fallback. The live journal is immutable."""
from pathlib import Path
import argparse
import json
import subprocess
import tempfile
import sys
from aura import repair72 as r, editor72 as editor, catalog72 as catalog
from aura.engineering import require,digest
from tools import catalog72 as store, trial72 as trial
from tools.trace66 import read,write
from tools.trial70 import create

FRESH=['burst','roundeven','saturate']


def search(main):
    summary=read(main/'summary.json')
    require(digest(summary)==read(main/'closed.json')['summary'],'open trial')
    pools=trial.prepare(main,main.parent/'validation/independent')
    details={}
    for domain in FRESH:
        if all(summary['results'][domain+'_'+arm]['outcome']=='HELD' for arm in ('balanced','failures')):
            x=pools[domain]
            details[domain]=editor.search(domain,r.SEEDS[domain],x['failures']+x['preserve'])
    return dict(origin='post-trial offline one-edit search',provider_calls=0,live_credit=False,
                campaign=digest(summary),scope=FRESH,results=details)


def evaluate(main,supplement):
    record=read(supplement/'proposals.json')
    require(digest(search(main))==digest(record),'search cannot be reproduced')
    extra=main.parent/'validation/reviewB/check_one.py'
    prior=store.load(main)[0]
    combined=dict(prior,entries=prior['entries'].copy())
    results={}
    for domain,item in record['results'].items():
        raw=item['selected']
        if raw is None:
            results[domain]=dict(status='NO_MATCH')
            continue
        seed=r.SEEDS[domain]
        primary=trial.oracle(main.parent/'validation/independent',domain,seed,raw)
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'candidate.txt'
            create(path,raw)
            other=r.providers._decode(subprocess.check_output(
                [sys.executable,'-IBS',str(extra),domain,str(path)],timeout=90))
        decision=r.decision(domain,seed,raw,primary)
        require(digest(primary)==digest(other),'independent evaluations disagree')
        results[domain]=dict(status=decision,primary=primary,secondary=other)
        if decision=='PASS' and primary['gained']>0:
            combined['entries'][domain+'_edit']=catalog.entry(domain,raw,primary,'0.7.2-offline')
    return dict(results=results,proposals=digest(record),catalog=digest(combined),provider_calls=0),combined


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('evidence',type=Path)
    parser.add_argument('supplement',type=Path)
    parser.add_argument('--stage',choices=['propose','grade','reload'],default='reload')
    parser.add_argument('--lookup',nargs='+')
    args=parser.parse_args()
    out=args.supplement
    if args.stage=='propose':
        write(out/'proposals.json',search(args.evidence))
        return
    scores,index=evaluate(args.evidence,out)
    if args.stage=='grade':
        write(out/'outcomes.json',scores)
        write(out/'catalog.json',index)
        return
    stored=read(out/'catalog.json')
    require(digest(scores)==digest(read(out/'outcomes.json')) and digest(stored)==scores['catalog'],
            'stale offline registry')
    if args.lookup:
        domain,*params=args.lookup
        results=catalog.lookup(stored,scores['catalog'],domain,list(map(int,params)))
    else:
        results={'provider_calls':0,'catalog':scores['catalog'],'checks':{}}
        for domain,rows in store.PROBES.items():
            present=any(v['domain']==domain for v in stored['entries'].values())
            votes=[catalog.lookup(stored,scores['catalog'],domain,values) for values in rows]
            if present:
                require(all(v.get('result') is expected for v,expected in zip(votes,(True,False))),
                        'bad diagnostic')
            else:
                require(all(v['action']=='HOLD' for v in votes),'bad missing tool')
            results['checks'][domain]=votes
    print(json.dumps(results,sort_keys=True,indent=2))


if __name__=='__main__':
    main()
