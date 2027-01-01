"""Look up an exact rule from the v0.7.3 release without starting any model."""
from pathlib import Path
import argparse
import json

from aura.catalog73 import lookup
from tools.trial73 import PRIOR
from tools.trace66 import read

RELEASE='1adf363005e76ebbf2c2181ba51efccae2ae1050047e27a93aa58e8851dd294b'


def diagnose(index,domain,*args):
    return lookup(index,RELEASE,PRIOR,domain,args)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('catalog',type=Path)
    parser.add_argument('domain')
    parser.add_argument('values',type=int,nargs='*')
    options=parser.parse_args()
    print(json.dumps(diagnose(read(options.catalog),options.domain,*options.values),sort_keys=True))
