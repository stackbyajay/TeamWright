"""Rebuild via a full offline replay and verify each fresh and inherited interface."""
import argparse
import json
from pathlib import Path
from aura import catalog76
from aura.engineering import digest,require
from tools import trial76
from tools.catalog75 import rebuild, PROBES, EXTRA, NEW, CASES
from tools.lookup76 import diagnose
from tools.trace66 import read,write

FRESH = {'slew':[[10,2,3,7],[10,2,3,2]], 'lanes':[[8,9,8],[8,9,0]],
         'crop':[[14,7,4],[14,7,3]], 'planar':[[7,3,5,7],[7,3,5,8]]}
PROBE_INPUTS = {**PROBES,**EXTRA,**NEW,**CASES,**FRESH,'unknown':[[1]]}


def probes(index,pin):
    checks = {}
    active = {v['domain'] for v in index['entries'].values()}
    for d,pairs in PROBE_INPUTS.items():
        results = [diagnose(index,pin,d,*args) for args in pairs]
        if d in ('unknown','roundeven','sequence') or (d in FRESH and d not in active):
            require(all(v['action']=='HOLD' for v in results),'unapproved tool')
        else:
            require(all(v.get('result') is want for v,want in zip(results,(True,False),strict=True)),
                    'incorrect result')
        checks[d] = results
    return dict(catalog=pin,checks=checks)


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('home',type=Path)
    parser.add_argument('--create',action='store_true')
    args = parser.parse_args()
    index = rebuild(args.home,trial=trial76,catalog=catalog76)
    pin = digest(index)
    path = args.home.parent/'reuse/catalog.json'
    if args.create:
        write(path,index)
    stored = read(path)
    require(digest(stored)==pin,'changed catalog')
    print(json.dumps(probes(stored,pin),indent=2,sort_keys=True))
