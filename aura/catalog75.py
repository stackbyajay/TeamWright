"""Extend a pinned catalog with verified results of paired investigations."""
from . import investigation75 as h, catalog74
from .engineering import require,digest

SCHEMA='teamwright-catalog/4'


def valid(domain,args,*,h=h):
    require(domain in h.NAMES and type(args) in (tuple,list) and len(args)==len(h.NAMES[domain])
            and all(type(n) is int for n in args),'wrong signature')
    require(tuple(args) in h.space(domain),'out of domain')


def entry(domain,raw,proof,exposed,*,h=h,version='0.7.5'):
    h.tree(domain,raw)
    require(h.decision(domain,raw,proof,exposed)=='PASS' and proof['gained']>0,'unverified')
    return dict(domain=domain,source=raw,source_sha256=h.tools70.fingerprint(raw),
                parameters=h.NAMES[domain],contract=h.CONTRACTS[domain],version=version,
                proof=digest(proof))


def lookup(index,pin,prior_pin,older_pin,legacy_pin,domain,args):
    require(digest(index)==pin and index['schema']==SCHEMA
            and digest(index['prior'])==prior_pin,'different catalog')
    if domain not in h.NAMES:
        return catalog74.lookup(index['prior'],prior_pin,older_pin,legacy_pin,domain,args)
    return current(index,domain,args)


def current(index,domain,args,*,h=h,version='0.7.5'):
    valid(domain,args,h=h)
    entries=index['entries']
    roles=sorted(k for k,v in entries.items() if v['domain']==domain)
    if not roles:
        return dict(action='HOLD',reason='MISSING_TOOL')
    votes=[]
    allowed={domain+'_'+p+'_'+a for p in h.ORDER[domain] for a in h.ARMS[domain]}
    # Preserve every approval but never count equivalent sources as additional votes.
    seen=set()
    for role in roles:
        item=entries[role]
        raw=item['source']
        require(role in allowed and item['parameters']==h.NAMES[domain] and item['contract']==h.CONTRACTS[domain]
                and item['source_sha256']==h.tools70.fingerprint(raw)
                and item['version']==version,'wrong interface')
        if raw in seen:
            continue
        seen.add(raw)
        vote=h.outputs(domain,raw,[[*args,None,None]])[0]
        if type(vote) is not bool:
            return dict(action='HOLD',reason='INVALID_OUTPUT')
        votes.append(vote)
    if len(set(votes))!=1:
        return dict(action='HOLD',reason='CONFLICT')
    return dict(action='REUSE',roles=roles,result=votes[0])
