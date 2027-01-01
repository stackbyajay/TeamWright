"""Read approved diagnostic expressions by exact interface and bounded arguments."""
from . import hybrid73 as h, catalog72
from .engineering import require, digest

SCHEMA='teamwright-catalog/2'


def valid(domain,args):
    require(domain in h.NAMES and type(args) in (list,tuple) and len(args)==len(h.NAMES[domain])
            and all(type(n) is int for n in args),'wrong signature')
    if domain=='overlap':
        a,b,c,d=args
        ok=0<=a<b<=20 and 0<=c<d<=20
    elif domain=='sequence':
        a,b,m=args
        ok=3<=m<=64 and 0<=a<m and 0<=b<m
    elif domain=='raster':
        row,col,width,index=args
        ok=0<=row<12 and 0<=col<width<=16 and 0<=index<192
    else:
        ok=all(-16<=n<=15 for n in args)
    require(ok,'out of domain')


def entry(domain,raw,proof):
    h.tree(domain,raw)
    require(h.decision(domain,raw,proof)=='PASS' and proof['gained']>0,'failed source')
    return dict(domain=domain,source=raw,source_sha256=h.tools70.fingerprint(raw),
                parameters=h.NAMES[domain],contract=h.CONTRACTS[domain],version='0.7.3',
                proof=digest(proof))


def lookup(index,pin,prior_pin,domain,args):
    """Fail closed if an implementation disagrees or its interface changed."""
    require(digest(index)==pin and index['schema']==SCHEMA and digest(index['prior'])==prior_pin,
            'different catalog')
    if domain not in h.NAMES:
        return catalog72.lookup(index['prior'],prior_pin,domain,args)
    valid(domain,args)
    entries=index['entries']
    roles=sorted(k for k,v in entries.items() if v['domain']==domain)
    if not roles:
        return dict(action='HOLD',reason='MISSING_TOOL')
    votes=[]
    for key in roles:
        item=entries[key]
        source=item['source']
        require(item['parameters']==h.NAMES[domain] and item['contract']==h.CONTRACTS[domain]
                and item['source_sha256']==h.tools70.fingerprint(source)
                and item['version']=='0.7.3' and key in {domain+'_'+arm for arm in h.ARMS[domain]},
                'wrong interface')
        result=h.run_rows(domain,source,[[*args,None,None]])[0]
        if type(result) is not bool:
            return dict(action='HOLD',reason='INVALID_OUTPUT')
        votes.append(result)
    if len(set(votes))!=1:
        return dict(action='HOLD',reason='CONFLICT')
    return dict(action='REUSE',roles=roles,result=votes[0])
