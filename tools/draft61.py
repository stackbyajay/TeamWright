"""Original shared draft generation. One local call per new specification."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aura import trial60 as t
from aura.engineering import require
PUBLIC=t.ROOT/'examples'/'diagnosis61'
KEYS=('fifo','relay','meter')
PRIVATE='8e0d6e4a7c10d97008a5fd52f9b554f64306f6a6d951a21c386bef4400d9ed21'
def plan():
    files={p.name:t.records.checksum(p) for p in PUBLIC.iterdir()}
    require(set(files)=={'public.json',*(k+'.txt' for k in KEYS)},'project changed')
    prompts={k:(PUBLIC/(k+'.txt')).read_text().strip()+'\n'+t.RULES+
             '\nReturn JSON with only key "source" containing the entire definition including def.'
             for k in KEYS}
    return dict(phase='shared-unassisted-drafts',version='0.6.1',model=t.comparison.IDENTITY,
        limit=t.LIMIT,schedule=list(KEYS),prompts=prompts,project=files,private=PRIVATE,
        script=t.records.checksum(Path(__file__)),code=t.revision(),
        inclusion='Use every supported draft with a reproducible public numeric mismatch. '
                  'First suitable public example in original order. No manual edits, no retries.')
def replay(folder,closure):
    return t.batch(folder,plan,closure=closure)
if __name__=='__main__':
    import argparse,json
    p=argparse.ArgumentParser()
    p.add_argument('folder',type=Path)
    g=p.add_mutually_exclusive_group(required=True)
    g.add_argument('--plan',action='store_true')
    g.add_argument('--approval')
    g.add_argument('--closure')
    a=p.parse_args()
    if a.plan:result=dict(study=t.digest(plan()),approval=t.permit(a.folder,plan()))
    elif a.closure:result=replay(a.folder,a.closure)[0]
    else:result=t.batch(a.folder,plan,approval=a.approval)[0]
    print(json.dumps(result,sort_keys=True))
