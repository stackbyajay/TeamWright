"""Retain each fully verified repair with its proof and the pinned earlier bank."""
from . import catalog75, independent76
from .engineering import require, digest

SCHEMA = 'teamwright-catalog/5'


def entry(domain,raw,proof,exposed):
    return catalog75.entry(domain,raw,proof,exposed,h=independent76,version='0.7.6')


def lookup(index,pin,prior_pin,older,legacy,initial,domain,args):
    require(digest(index)==pin and index['schema']==SCHEMA and digest(index['prior'])==prior_pin,
            'unrecognized release')
    if domain in independent76.NAMES:
        return catalog75.current(index,domain,args,h=independent76,version='0.7.6')
    return catalog75.lookup(index['prior'],prior_pin,older,legacy,initial,domain,args)
