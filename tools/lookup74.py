"""Look up an exact rule from the v0.7.4 release without starting any model."""
from pathlib import Path
import argparse
import json

from aura.catalog74 import lookup
from tools.trial73 import PRIOR as LEGACY
from tools.trial74 import PRIOR
from tools.trace66 import read

RELEASE='b5954ac9a81ae49536d486dc9f137091cf2b037354aad2fa523d4654ac2b4e2c'


def diagnose(index,domain,*args):
    return lookup(index,RELEASE,PRIOR,LEGACY,domain,args)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('catalog',type=Path)
    parser.add_argument('domain')
    parser.add_argument('values',type=int,nargs='*')
    options=parser.parse_args()
    print(json.dumps(diagnose(read(options.catalog),options.domain,*options.values),sort_keys=True))
