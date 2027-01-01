"""Versioned, exact-contract diagnostic tools, loaded as data only."""
from . import repair72 as r
from .engineering import require, digest

SCHEMA='teamwright-catalog/1'


def entry(domain,source,proof,version):
    r.tree(domain,source)
    return dict(domain=domain,source=source,source_sha256=r.lang.fingerprint(source),
                parameters=list(r.NAMES[domain]),contract=r.CONTRACTS[domain],
                proof=digest(proof),version=version)


def lookup(index, expected_digest, domain, args):
    """Use a catalog with an independently supplied, verified identity.

    Unknown contracts, inconsistent results and non-exhaustive counterexamples
    have no positive or negative diagnostic authority.
    """
    require(digest(index)==expected_digest and index['schema']==SCHEMA,'changed catalog')
    bank=index['entries']
    roles=sorted(key for key,value in bank.items() if value['domain']==domain)
    if not roles:
        return dict(action='HOLD',reason='MISSING_TOOL')
    r.valid_args(domain,args)
    votes=[]
    for key in roles:
        item=bank[key]
        raw=item['source']
        require(item['parameters']==r.NAMES[domain] and item['contract']==r.CONTRACTS[domain]
                and item['source_sha256']==r.lang.fingerprint(raw),'wrong interface')
        try:
            votes.append(r.observe(domain,raw,args))
        except (ValueError,SyntaxError,ArithmeticError,RecursionError):
            return dict(action='HOLD',reason='INVALID_OUTPUT')
    if len(set(votes))!=1:
        return dict(action='HOLD',reason='CONFLICT')
    if domain=='coverage':
        # The historical set is sampled. Recheck the exact invariant on every use.
        n,w,k=args
        if votes[0] is not ((k-1)*w<n<=k*w):
            return dict(action='HOLD',reason='UNVERIFIED_COUNT')
    return dict(action='REUSE',roles=roles,result=votes[0])
