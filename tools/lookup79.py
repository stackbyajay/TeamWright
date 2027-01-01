"""Look up a retained implementation without running a model."""
from pathlib import Path
import argparse
import json
from aura import evidence79 as h, tools70
from aura.engineering import require,digest
from tools.trial79 import PRIOR
from tools.lookup78 import diagnose as inherited
from tools.trace66 import read


SCHEMA='teamwright-catalog/8'


def diagnose(index,identity,domain,*args):
    require(digest(index)==identity and index['schema']==SCHEMA and
            digest(index['prior'])==PRIOR,'wrong release')
    if domain not in index['entries']:
        return inherited(index['prior'],PRIOR,domain,*args)
    require(domain in h.FRESH+h.HISTORY and h.legal(domain,args),'outside verified domain')
    entry=index['entries'][domain]
    require(entry['domain']==domain and entry['parameters']==h.NAMES[domain] and
            entry['contract']==h.CONTRACTS[domain] and entry['version']=='0.7.9' and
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
