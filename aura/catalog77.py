"""A checked catalog overlay. Old entries stay addressable without duplicate votes."""
from . import selftest77 as h, catalog76
from .engineering import require,digest

SCHEMA='teamwright-catalog/6'


def lookup(index,pin,prior_pin,older,oldest,legacy,initial,domain,args):
    require(digest(index)==pin and index['schema']==SCHEMA and digest(index['prior'])==prior_pin,
            'incorrect release identity')
    entries=index['entries']
    if domain not in h.NAMES or domain not in entries:
        return catalog76.lookup(index['prior'],prior_pin,older,oldest,legacy,initial,domain,args)
    require(type(args) in (list,tuple) and all(type(x) is int for x in args)
            and tuple(args) in h.space(domain),'outside contract')
    item=entries[domain]
    raw=item['source']
    require(item['domain']==domain and item['parameters']==h.NAMES[domain] and item['version']=='0.7.7'
            and h.tools70.fingerprint(raw)==item['source_sha256'] and item['contract']==h.CONTRACTS[domain]
            and item['role'] in {domain+'_'+a for a in h.METHODS},'incorrect interface')
    value=h.outputs(domain,raw,[[*args,None,None]])[0]
    require(type(value) is bool,'invalid diagnostic result')
    prior=catalog76.lookup(index['prior'],prior_pin,older,oldest,legacy,initial,domain,args)
    if prior['action']=='REUSE':
        require(value is prior['result'],'inconsistent historical result')
        return prior
    require(prior.get('reason')=='MISSING_TOOL','prior result cannot be replaced')
    return dict(action='REUSE',roles=[item['role']],result=value)
