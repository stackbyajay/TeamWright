"""Exploratory third condition. Withhold failed source after the paired run.

Never pool this arm with the prespecified comparison. It has the same caps,
tests and public observations, in reverse module order. No targeted rerun.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from aura import duel60 as duel, measure60, trial60 as t
from aura.engineering import digest, require

def prepare(draft,reference,pair,closure):
    original,files,public=duel.prepare(draft,reference)
    paired=original()
    # The prior collection must already be closed. Only the hash and the
    # public plan are used, never the other arms' outputs or private scores.
    require(paired['failed']==['runs','blocks'],'requires two original failures')
    prompts={}
    for name in reversed(paired['failed']):
        msg=paired['prompts'][name+'-rewrite']
        prefix='Failed source:\n'+files[name+'.py']+'\n'
        require(msg.count(prefix)==1,'expected one draft')
        clean=msg.replace(prefix,'')
        require(all(code not in clean for code in files.values()),'source exposed')
        prompts[name+'-fresh']=clean
    plan=dict(phase='exploratory-source-withheld',paired=closure,paired_study=digest(paired),
              model=paired['model'],draft=paired['draft'],baseline=paired['baseline'],
              project=paired['project'],observed=paired['observed'],private=paired['private'],
              challenge=paired['challenge'],code=paired['code'],schedule=list(prompts),
              wrapper=t.records.checksum(Path(__file__)),limit=t.LIMIT,prompts=prompts)
    def build():
        require(plan['wrapper']==t.records.checksum(Path(__file__)),'wrapper changed')
        require(digest(original())==plan['paired_study'],'study changed')
        require(t.records.checksum(pair/'closed.json')==closure,'wrong prior receipt')
        entry=t.records.read(pair/'closed.json')
        require(entry['study']==plan['paired_study'] and entry['calls']==4,'wrong prior comparison')
        paths=list(pair.iterdir())
        require(all(p.is_file() and not p.is_symlink() for p in paths)
                and {p.name:t.records.checksum(p) for p in paths if p.name!='closed.json'}
                ==entry['entries'],'prior records changed')
        return plan
    # Reconstruct prior requests, receipts and counters once before proceeding.
    t.batch(pair,original,closure=closure)
    build()
    return build,files,public

def collect(draft,reference,pair,closure,folder,approval):
    build,_,_=prepare(draft,reference,pair,closure)
    return t.batch(folder,build,approval=approval)[0]

def verify(draft,reference,pair,closure,folder,fresh):
    build,files,public=prepare(draft,reference,pair,closure)
    proof,answers=t.batch(folder,build,closure=fresh)
    spec=build()
    raw,selected,modules={},files.copy(),{}
    require(proof['calls']==len(files)==2,'missing request')
    for name in t.NAMES:
        fn=name+'.py'
        row,source=duel._classify('rewrite',answers[name+'-fresh'],files[fn],name,public)
        modules[name]=row
        if source is not None:
            raw[fn]=source
            if row['decision']=='PUBLIC_PASS':
                selected[fn]=source
    usage={k:sum(row['meter'][k] for row in modules.values()) for k in ('input','output','ns')}
    return dict(**proof,draft=reference,paired=closure,baseline=files,before=spec['observed'],
                phase=spec['phase'],private=spec['private'],challenge=spec['challenge'],
                limits=t.LIMIT,arm=dict(raw=raw,selected=selected,modules=modules,usage=usage))

def grade(draft,reference,pair,closure,folder,fresh,private):
    result=verify(draft,reference,pair,closure,folder,fresh)
    require(t.records.checksum(private)==result['private'],'wrong oracle')
    hidden=t.records.read(private)
    public=t.records.read(t.PROJECT/'public.json')
    require(t.records.checksum(private)==result['private'] and digest(t.project())==duel.PROJECT,
            'grading data changed')
    scores={}
    def score(files):
        key=digest(files)
        if key not in scores:
            scores[key]={**measure60.measure(files,public,'public'),
                         **measure60.measure(files,hidden,'private')}
            require(len(scores[key])==70,'missing case IDs')
        return scores[key]
    base=score(result['baseline'])
    require(all(base[k]==v for k,v in result['before'].items()),'unstable baseline')
    arm=result['arm']
    for name in ['raw','selected']:
        arm[name+'_delta']=(duel.delta(base,score(arm[name]))
              if arm[name].keys()==result['baseline'].keys() else None)
    change=arm['selected_delta']
    require(change is not None,'missing selection')
    accepted=all(r['decision']=='PUBLIC_PASS' for r in arm['modules'].values())
    complete=accepted and change['gains'] and not change['unresolved'] and not change['losses']
    arm['status']='REGRESSION' if change['losses'] else 'RECOVERED' if complete else 'UNRESOLVED'
    return dict(**result,scores=scores,promoted=False,
                route='INDEPENDENT_REVIEW' if complete else 'ESCALATE_TO_OWNER')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','collect','verify','grade'])
    parser.add_argument('draft',type=Path)
    parser.add_argument('pair',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--reference',required=True)
    parser.add_argument('--closure',required=True)
    parser.add_argument('--fresh')
    parser.add_argument('--approval')
    parser.add_argument('--private',type=Path)
    a=parser.parse_args()
    args=(a.draft,a.reference,a.pair,a.closure)
    if a.action=='plan':
        build,_,_=prepare(*args)
        plan=build()
        result=dict(study=digest(plan),approval=t.permit(a.folder,plan),order=plan['schedule'],
                limit=plan['limit'],prior=plan['paired'],draft=plan['baseline'],
                reserves={k:t.wire.reserve(p) for k,p in plan['prompts'].items()})
    elif a.action=='collect':
        require(a.approval,'approval required')
        result=collect(*args,a.folder,a.approval)
    else:
        require(a.fresh,'new closure required')
        if a.action=='verify':
            result=verify(*args,a.folder,a.fresh)
        else:
            require(a.private,'private pack required')
            result=grade(*args,a.folder,a.fresh,a.private)
    print(json.dumps(result,sort_keys=True,indent=2))
if __name__=='__main__':
    main()
