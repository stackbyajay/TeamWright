"""Offline diagnostic command and independent catalog replay."""
import argparse
import json
from pathlib import Path

from aura import catalog69, diagnostics69
from aura.engineering import digest, require
from tools.trace66 import read, sha


def run(trace, *, library=None, trusted=None, more=None, budget=4):
    require((library is None)==(trusted is None), 'supply both catalog and independent approval')
    catalog=catalog69.load(library,trusted) if library else None
    return diagnostics69.select(read(trace),catalog=catalog,followup=(lambda:read(more))
                                if more is not None else None,budget=budget)


def replay(home):
    folder=home.parent/'validation/reviewB'
    path=folder/'approved.json'
    require(sha(path)==catalog69.BUNDLED_SHA256, 'changed approval')
    training=json.loads((folder/'train.json').read_bytes())
    proposals=[diagnostics69.select(trace) for trace in training]
    require(digest(proposals)==digest(json.loads((home/'proposals.json').read_bytes())),
            'proposals changed')
    saved=read(path)
    catalog=catalog69.load(path,catalog69.BUNDLED_SHA256)
    used=[]
    for trace, receipt, proposed, fresh in zip(training,saved['receipts'],proposals,
                                                saved['reuse'],strict=True):
        require(receipt['training']==[trace] and proposed['proposal']==receipt['tool'],
                'approval for wrong proposal')
        require(fresh not in [trace, receipt['challenge']], 'reused a prior measurement')
        result=diagnostics69.select(fresh,catalog=catalog)
        require(result['status']=='MATCH' and result['origin']=='registry' and
                result['tool']=='pcm-'+digest(receipt['tool']), 'wrong diagnostic on reuse')
        used.append(result)
    return dict(proposed=len(proposals), registered=len(catalog.programs()),
                catalog_sha256=sha(path), fresh_reuse=used, provider_calls=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('trace',type=Path,nargs='?')
    parser.add_argument('--more',type=Path,help='one optional additional measurement')
    parser.add_argument('--library',type=Path)
    parser.add_argument('--trusted',help='independently approved catalog SHA-256')
    parser.add_argument('--budget',type=int,default=4)
    parser.add_argument('--replay',type=Path,help='recheck the recorded experiment directory')
    args=parser.parse_args()
    if args.replay:
        require(not (args.trace or args.library or args.more or args.trusted), 'replay only')
        result=replay(args.replay)
    else:
        require(args.trace is not None,'measurement file required')
        result=run(**{k:v for k,v in vars(args).items() if k!='replay'})
    print(json.dumps(result,indent=2,sort_keys=True))


if __name__=='__main__':
    main()
