"""Verify local records and grade only inspected proposals. Never contact a provider."""
from pathlib import Path
import json,hashlib
from tools import clip65, trace66 as run
from aura import trace66 as t, mission57, diagnosis65, position_checks
from aura.engineering import digest, require


def reviewed_program(value, pin):
    require(type(value) is dict and set(value)=={'clip_positions.py'},'wrong module')
    source=value['clip_positions.py']
    require(type(source) is str and 0<len(source.encode())<=8192 and
            hashlib.sha256(source.encode()).hexdigest()==pin,'unreviewed repair')
    return source


def integration(plan,key,diagnosis,source):
    case=plan['cases'][key]
    require(t.grade(key,case,diagnosis)['status']=='PASS','diagnosis failed')
    approved=t.truth(key,case)
    return integrate_pcm(plan['helpers'],approved,source)


def integrate_pcm(helpers,approved,source):
    """Apply the same 15-check PCM gate and dependency test in both studies."""
    private=dict(clip65.CASE,diagnosis=digest(approved))
    changes={n:{n+'.py':v} for n,v in helpers.items()}
    changes['diagnosis']={'diagnosis.py':diagnosis65.PREFIX+json.dumps(approved)}
    changes['repair']={'clip_positions.py':source}
    test={'test_integrated.py':mission57.MARKER+json.dumps(private,separators=(',',':'))+'\n'}
    verdict=mission57.evaluate(test,changes)
    if verdict['status']=='PASS':
        mission57.check_saved(dict(evaluation57=verdict),test,
                              {n:s for g in changes.values() for n,s in g.items()})
    return verdict


def ledger(home,approved,*,collector=run,order=t.ORDER):
    """Check closed inventory, both eligibility decisions and chronological request records."""
    plan=collector.frozen(home)
    files=list((home/'calls').iterdir())
    require(all(p.is_file() and not p.is_symlink() for p in files),'unexpected call entry')
    require(collector.read(home/'closed.json')=={p.name:collector.sha(p) for p in files},'changed journal')
    require(collector.read(home/'lock.json')==dict(plan=collector.PLAN,approval=approved),'wrong approval')
    results={k:collector.diagnose(home,k) for k in order}
    require(digest(results)==digest(collector.read(home/'diagnoses.json')),'diagnosis mismatch')
    eligible=[k for k in order if results[k]['status']=='PASS']
    names=set()
    last=0
    costs=[]
    repairs={}
    for stage,lanes in [('diagnosis',order),('repair',eligible)]:
        for lane in lanes:
            paths=collector.panel(home,lane,stage)
            req,raw,meter=paths
            names.update(p.name for p in paths if p.exists())
            if stage=='repair':
                status,value=collector.recorded(home,lane,stage,results[lane]['answer'])
                repairs[lane]=dict(status=status,value=value)
            record,measure=collector.read(req),collector.read(meter)
            started=record['started_ns']
            require(started>=last-1000000,'overlap or wrong order')
            last=started+round(measure['elapsed_seconds']*10**9)
            if raw.exists() and measure['status']=='OK':
                reply=collector.read(raw)
                require(reply.get('truncated',False) is False and
                        reply.get('message',{}).get('truncated',False) is False,
                        'unexpected truncation')
            costs.append(dict(lane=lane,stage=stage,**{k:measure[k] for k in
                ('status','elapsed_seconds','prompt_tokens','output_tokens','at_token_ceiling')}))
    require(names=={p.name for p in files} and len(costs)<=8,'unexpected or missing calls')
    return dict(diagnoses=results,calls=costs,repairs=repairs)


def check(home,pins,approved):
    plan=run.frozen(home)
    closed=ledger(home,approved)
    diagnostics=closed['diagnoses']
    for lane,item in diagnostics.items():
        if 'answer' in item:
            item['observations']=position_checks.explain(plan['cases'][lane[0]],item['answer'])
            require(not item['observations'] or item['status']!='PASS','conflicting numerical checks')
    repairs=closed['repairs']
    require(set(pins)==set(repairs),'source review inventory')
    for lane,review in repairs.items():
        if review['status']!='OK':
            require(pins[lane] is None,'non-program receipt')
            continue
        if pins[lane] is None:
            review.update(status='REJECTED_AT_INSPECTION')
            continue
        src=reviewed_program(review.pop('value'),pins[lane])
        outcome=integration(plan,lane.split('-')[0],diagnostics[lane]['answer'],src)
        review.update(integration=outcome,status=outcome['status'],source_sha256=pins[lane])
    by_style={}
    for style in ['columns','rows']:
        lanes=[key+'-'+style for key in 'pq']
        costs=[row for row in closed['calls'] if row['lane'] in lanes]
        detail={k:sum(diagnostics[n].get('answer',{}).get(k)==t.truth(n[0],plan['cases'][n[0]])[k]
                      for n in lanes) for k in t.SCHEMA['required']}
        by_style[style]=dict(cases=2,exact=sum(diagnostics[k]['status']=='PASS' for k in lanes),
                             fields=detail,repair_attempts=sum(k in repairs for k in lanes),
                             integration_passes=sum(repairs.get(k,{}).get('status')=='PASS' for k in lanes),
                             calls=len(costs),seconds=round(sum(c['elapsed_seconds'] for c in costs),4),
                             **{k:sum(c[k] for c in costs) if all(type(c[k]) is int for c in costs) else None
                                for k in ['prompt_tokens','output_tokens']})
    return dict(**closed,by_style=by_style)


if __name__=='__main__':
    import sys
    folder=Path(sys.argv[1])
    manifest=run.read(folder/'inspection.json')
    print(json.dumps(check(folder,manifest['pins'],manifest['approval']),indent=2,sort_keys=True))
