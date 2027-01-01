"""Look up a retained implementation without running a model."""
from pathlib import Path
import argparse
import json
from aura import catalog78, reconstruct78 as h, tools70
from aura.engineering import require,digest
from tools.trial78 import PRIOR
from tools.lookup77 import diagnose as inherited
from tools.trace66 import read


def legal(d,args):
    require(type(args) in (tuple,list) and len(args)==len(h.NAMES[d]) and
            all(type(x) is int for x in args),'invalid signature')
    if d=='weave':
        r,n,s=args
        return 2<=n<=15 and 0<=r<n and 0<=s<n
    if d=='mirror':
        i,n,k=args
        return 2<=n<=13 and -20<=i<=20 and 0<=k<n
    if d=='fade':
        l,r,t,n,y=args
        return 1<=n<=6 and 0<=t<=n and all(-5<=a<=5 for a in (l,r,y))
    if d=='turn':
        end,guard,start=args
        return 0<=end<=20 and 0<=guard<=6 and 0<=start<=20
    if d=='stripe':
        i,n,k=args
        return 0<=i<=95 and 2<=n<=8 and 0<=k<n
    if d=='ramp':
        t,n,w,v=args
        return 1<=n<=9 and 0<=w<=5 and 0<=t<=24 and 0<=v<=9
    return tuple(args) in h.prior.space(d)


def diagnose(index,identity,domain,*args):
    require(digest(index)==identity and index['schema']==catalog78.SCHEMA and
            digest(index['prior'])==PRIOR,'wrong release')
    if domain not in index['entries']:
        return inherited(index['prior'],PRIOR,domain,*args)
    require(domain in h.FRESH+h.HISTORY and legal(domain,args),'outside verified domain')
    entry=index['entries'][domain]
    require(entry['domain']==domain and entry['parameters']==h.NAMES[domain] and
            entry['contract']==h.CONTRACTS[domain] and entry['version']=='0.7.8' and
            entry['role'] in {domain+'_'+a for a in h.ARMS} and
            entry['source_sha256']==tools70.fingerprint(entry['source']),'changed catalog entry')
    value=h.outputs(domain,entry['source'],[[*args,None,None]])[0]
    require(type(value) is bool,'invalid result')
    return dict(action='REUSE',roles=[entry['role']],result=value)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('catalog',type=Path)
    p.add_argument('identity')
    p.add_argument('domain')
    p.add_argument('values',type=int,nargs='*')
    opt=p.parse_args()
    print(json.dumps(diagnose(read(opt.catalog),opt.identity,opt.domain,*opt.values),sort_keys=True))
