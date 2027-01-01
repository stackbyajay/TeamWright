"""Matched repair and rewrite of a fresh local failure. Offline grading only."""
import argparse
import json
from pathlib import Path

from . import human_eval, measure60, study57 as records, trial60 as trial
from .engineering import digest, require, unique_object

CHALLENGE='7f0158175e943b9b87d93a03c6778dfbae7fef231de3ec0fe56258ac47b69982'
PROJECT='1fa1ce7266191ec9fa768d570b85cc610734e4ebea4b429f51cf50244513596b'

def decode(text,*,draft=False):
    try:
        data=json.loads(text,object_pairs_hook=unique_object)
        fields={'source'} if draft else {'diagnosis','source'}
        if (type(data) is dict and data.keys()==fields and human_eval._valid(data['source'])
                and (draft or type(data['diagnosis']) is str and data['diagnosis'].strip())):
            return data
    except (ValueError,RecursionError,TypeError):
        pass
    return None

def _prompt(name,code,examples,observations,arm):
    lines=[(trial.PROJECT/(name+'.txt')).read_text().strip(),'Failed source:',code,
           'Public examples (input -> expected | observed)']
    for n,(args,wanted) in enumerate(examples,1):
        result=observations[f'public/{name}/{n:02d}']
        if name=='blocks':
            args=[[tuple(x) for x in args[0]],*args[1:]]
        actual=(list(map(tuple,result['actual'])) if 'actual' in result
                else result.get('reason',result['status']))
        lines.append(f'{tuple(args)} -> {list(map(tuple,wanted))} | {actual}')
    body=measure60.edit(code,code)['body']
    if arm=='targeted':
        lines.append('Make a targeted repair. Keep the signature, names and indentation. '
                     f'Keep at least {(body+1)//2} original body lines verbatim in order. '
                     f'Remove at most {body//2} lines and add at most {(body+1)//2}. '
                     'Only fix faulty operations. A replacement counts as a removal and addition.')
    else:
        lines.append('Write a complete replacement from scratch. Rebuild the algorithm from '
                     'the contract. Keep the signature. No line retention requirement.')
    lines.extend([trial.RULES,'Return only a JSON object with "diagnosis" (one short sentence '
                  'naming the faulty operation and its effect) and "source" (entire corrected '
                  'function including def). No markdown.'])
    return '\n'.join(lines)

def prepare(draft,reference):
    proof,replies=trial.batch(draft,trial.seed,closure=reference)
    require(digest(trial.project())==PROJECT,'wrong project')
    public=records.read(trial.PROJECT/'public.json')
    files={}
    for name,item in replies.items():
        data=decode(item['text'],draft=True)
        require(data,'no usable draft')
        files[name+'.py']=data['source']
    before=measure60.measure(files,public,'public')
    require(len(before)==12 and all(r['status']!='UNSUPPORTED' for r in before.values()),
            'no executable draft')
    failed=[s for s in trial.NAMES if any(v['status']!='PASS' for k,v in before.items()
                                          if k.startswith('public/'+s+'/'))]
    require(failed,'no public failure')
    prompts={}
    for i,name in enumerate(failed):
        for arm in (trial.ARMS if i%2==0 else reversed(trial.ARMS)):
            prompts[name+'-'+arm]=_prompt(name,files[name+'.py'],public[name],before,arm)
    plan=dict(phase='paired',version='0.6.0',model=trial.comparison.IDENTITY,draft=proof,
              baseline=digest(files),observed=before,failed=failed,schedule=list(prompts),
              prompts=prompts,code=trial.revision(),project=trial.project(),
              private=trial.PRIVATE,challenge=CHALLENGE,limit=trial.LIMIT)
    # Revalidate the entire seed receipt and every dependency before each request.
    # The observed outcomes are regenerated once per execution, never from live replies.
    def build():
        check,_=trial.batch(draft,trial.seed,closure=reference)
        require(check==proof and plan['code']==trial.revision() and
                plan['project']==trial.project(),'repair input changed')
        return plan
    build()
    return build,files,public

def collect(draft,reference,folder,approval):
    build,_,_=prepare(draft,reference)
    return trial.batch(folder,build,approval=approval)[0]

def _classify(arm,answer,old,name,public):
    data=decode(answer['text'])
    info=dict(meter=answer['meter'],finish=answer['finish'],decision='INVALID_REPLY')
    if data is None:
        return info,None
    source=data['source']
    diff=measure60.edit(old,source)
    observed=measure60.measure({name+'.py':source},{name:public[name]},'public')
    info.update(edit=diff,source=digest(source),diagnosis=data['diagnosis'],public=observed)
    statuses={r['status'] for r in observed.values()}
    if 'UNSUPPORTED' in statuses:
        info['decision']='UNSUPPORTED'
    elif not diff['changed']:
        info['decision']='UNCHANGED'
    elif arm=='targeted' and not diff['targeted']:
        info['decision']='OUT_OF_SCOPE'
    elif statuses!={'PASS'}:
        info['decision']='PUBLIC_FAILURE'
    else:
        info['decision']='PUBLIC_PASS'
    return info,source

def verify(draft,reference,folder,closure):
    build,baseline,public=prepare(draft,reference)
    proof,answers=trial.batch(folder,build,closure=closure)
    plan=build()
    report={}
    for arm in trial.ARMS:
        raw,selected=baseline.copy(),baseline.copy()
        modules={}
        for name in plan['failed']:
            fn=name+'.py'
            info,source=_classify(arm,answers[name+'-'+arm],baseline[fn],name,public)
            modules[name]=info
            if source is None:
                del raw[fn]
            else:
                raw[fn]=source
                if info['decision']=='PUBLIC_PASS':
                    selected[fn]=source
        report[arm]=dict(modules=modules,raw=raw,selected=selected,
            usage={k:sum(row['meter'][k] for row in modules.values()) for k in ('input','output','ns')})
    require(proof['calls']==2*len(plan['failed']),'incomplete pair')
    return dict(**proof,draft=reference,baseline=baseline,before=plan['observed'],arms=report,
                failed=plan['failed'],limits=trial.LIMIT,private=trial.PRIVATE,challenge=CHALLENGE)

def delta(before,after):
    require(before.keys()==after.keys() and before,'changed case inventory')
    def passed(rows):
        return {k for k,v in rows.items() if v['status']=='PASS'}
    old,new=passed(before),passed(after)
    return dict(passes=len(new),total=len(before),gains=sorted(new-old),
                losses=sorted(old-new),unresolved=sorted(before.keys()-new))

def grade(draft,reference,folder,closure,private):
    result=verify(draft,reference,folder,closure)
    require(records.checksum(private)==result['private'],'private cases changed')
    hidden=records.read(private)
    public=records.read(trial.PROJECT/'public.json')
    require(records.checksum(private)==result['private'] and digest(trial.project())==PROJECT,
            'cases changed during grading')
    require({k:len(v) for k,v in hidden.items()}==dict(runs=20,blocks=20,integrated=18),
            'wrong case counts')
    measured={}
    def score(files):
        key=digest(files)
        if key not in measured:
            measured[key]={**measure60.measure(files,public,'public'),
                           **measure60.measure(files,hidden,'private')}
            require(len(measured[key])==70,'incomplete grade')
        return measured[key]
    baseline=score(result['baseline'])
    require(all(baseline[k]==v for k,v in result['before'].items()),'unstable public grade')
    for item in result['arms'].values():
        for field in ('raw','selected'):
            files=item[field]
            item[field+'_delta']=(delta(baseline,score(files))
                                  if files.keys()==result['baseline'].keys() else None)
        selected=item['selected_delta']
        accepted=all(m['decision']=='PUBLIC_PASS' for m in item['modules'].values())
        item['status']=('REGRESSION' if selected['losses'] else
                'RECOVERED' if accepted and selected['gains'] and not selected['unresolved']
                else 'UNRESOLVED')
    # Routing is advice only. No automated acceptance or hosted dispatch.
    complete=[arm for arm,item in result['arms'].items() if item['status']=='RECOVERED']
    route='INDEPENDENT_REVIEW' if complete else 'ESCALATE_TO_OWNER'
    return dict(**result,scores=measured,baseline_delta=delta(baseline,baseline),
                route=route,eligible=complete,promoted=False)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['plan','collect','verify','grade'])
    parser.add_argument('draft',type=Path)
    parser.add_argument('folder',type=Path)
    parser.add_argument('--reference',required=True)
    parser.add_argument('--closure')
    parser.add_argument('--approval')
    parser.add_argument('--private',type=Path)
    a=parser.parse_args()
    args=(a.draft,a.reference,a.folder)
    if a.action=='plan':
        build,_,_=prepare(a.draft,a.reference)
        plan=build()
        result=dict(study=digest(plan),approval=trial.permit(a.folder,plan),order=plan['schedule'],
                    limit=trial.LIMIT,failed=plan['failed'],baseline=plan['baseline'],
                    reserves={k:trial.wire.reserve(p) for k,p in plan['prompts'].items()})
    elif a.action=='collect':
        require(a.approval,'missing approval')
        result=collect(*args,a.approval)
    else:
        require(a.closure,'missing closure')
        if a.action=='verify':
            result=verify(*args,a.closure)
        else:
            require(a.private,'missing test pack')
            result=grade(*args,a.closure,a.private)
    print(json.dumps(result,sort_keys=True,indent=2))

if __name__=='__main__':
    main()
