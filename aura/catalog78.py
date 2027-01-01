"""Search the approved bank by interface. Verify semantics in the current workload before routing."""
from .engineering import digest,require
from . import tools70, reconstruct78 as study

SCHEMA='teamwright-catalog/7'


def entries(index,identity):
    require(digest(index)==identity,'changed tool bank')
    while index is not None:
        for key,item in index['entries'].items():
            yield key,item
        index=index.get('prior')


def search(index,identity,domain,parameters):
    hits={}
    for key,item in entries(index,identity):
        if item['domain']!=domain or item['parameters']!=parameters:
            continue
        raw=item['source']
        require(tools70.fingerprint(raw)==item['source_sha256'],'changed source')
        hits.setdefault(raw,(key,item))
    return list(hits.values())


def route(index,identity,domain,parameters,contract,assess):
    require(domain in study.DOMAINS and parameters==study.NAMES[domain]
            and contract==study.CONTRACTS[domain],'unrecognized target contract')
    matches=search(index,identity,domain,parameters)
    tried=[]
    eligible=[]
    for role,item in matches:
        raw=item['source']
        proof=assess(raw)
        require(type(proof) is dict and type(proof.get('heldout')) is dict,'missing full-domain grade')
        passed=study.grade(domain,study.SEEDS[domain],raw,proof)=='PASS'
        tried.append(dict(role=role,source=item['source_sha256'],grade=digest(proof),
                          contract_changed=contract!=item['contract'],passed=passed))
        if passed:
            eligible.append((len(raw),role,raw))
    receipt=dict(domain=domain,bank=identity,tried=tried,contract=digest(contract))
    if eligible:
        _,role,raw=min(eligible)
        return dict(receipt,action='REUSE',role=role,source=tools70.fingerprint(raw)),raw
    return dict(receipt,action='COMPARE'),None
