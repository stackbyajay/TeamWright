"""Reuse an approved diagnostic by checking the pinned release identity first."""
from pathlib import Path
import argparse
import json

from aura.catalog77 import lookup
from tools.trial73 import PRIOR as LEGACY
from tools.trial74 import PRIOR as OLDER
from tools.trial75 import PRIOR as BASE
from tools.trial76 import PRIOR as PREVIOUS
from tools.trial77 import PRIOR
from tools.trace66 import read


def diagnose(index,identity,domain,*args):
    return lookup(index,identity,PRIOR,PREVIOUS,BASE,OLDER,LEGACY,domain,args)


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('catalog',type=Path)
    p.add_argument('identity',help='Canonical ID from a checked release')
    p.add_argument('domain')
    p.add_argument('values',type=int,nargs='*')
    opt=p.parse_args()
    print(json.dumps(diagnose(read(opt.catalog),opt.identity,opt.domain,*opt.values),sort_keys=True))
