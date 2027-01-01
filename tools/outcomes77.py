"""Predeclared thresholds. Keep archived calibrations and fresh inference separate."""
from collections import Counter
from .trace66 import read
from aura import selftest77 as h
from aura.engineering import digest,require


def section(domains,result,first_checks):
    wins={a:[] for a in h.METHODS}
    rescues={a:[] for a in h.METHODS}
    semantic=[]
    triggers=[]
    clean=[]
    first_pass=[]
    missed=[]
    reasons={a:Counter() for a in h.METHODS}
    for d in domains:
        first=result['firsts'][d]
        marks=first_checks.get(d)
        if marks is not None:
            require(digest(marks)==first['grade'] and marks['passed']==first['passed'] and
                    marks['total']==h.TOTALS[d],'initial score drift')
            if marks['status']=='PASS':
                first_pass.append(d)
            if (first['status']=='MISMATCH' and marks['errors']==0 and first['failed']
                    and all(type(x) is bool for x in first['results'])):
                semantic.append(d)
        if first.get('eligible'):
            triggers.append(d)
        if first.get('status')=='CLEAN':
            clean.append(d)
            if d not in first_pass:
                missed.append(d)
        for a in h.METHODS:
            key=d+'_'+a
            r=result['results'][key]
            require(r['corrected']==(d in triggers)==(key in result['calls']),'correction eligibility drift')
            reasons[a][r['reason']]+=1
            if r['outcome']=='PASS':
                require(r['reason']=='VERIFIED' and r['integration']=='PASS' and
                        r['queue']=='READY_FOR_REVIEW' and r['passed']==h.TOTALS[d]
                        and r['lost_seed']==0 and r['lost_draft'] in (None,0),'unverified win')
                wins[a].append(d)
                if d in triggers:
                    rescues[a].append(d)
    return dict(cases=list(domains),wins=wins,recovered=rescues,triggers=triggers,semantic=semantic,
                clean=clean,first_pass=first_pass,hidden_only=missed,reasons={a:dict(v) for a,v in reasons.items()})


def coaching(fresh):
    """Only an executable, non-erroring fresh draft with a wrong visible Boolean qualifies."""
    eligible={}
    baseline=set(fresh['wins']['plain'])
    for arm in ('exact','hybrid'):
        gain=(set(fresh['recovered'][arm])-baseline)&set(fresh['semantic'])
        if gain and len(fresh['wins'][arm])>len(baseline):
            eligible[arm]=sorted(gain)
    return eligible


def summarize(home):
    spec=read(home/'plan.json')
    result=read(home/'summary.json')
    close=read(home/'closed.json')
    lock=read(home/'lock.json')
    require(digest(result)==close['summary'] and result['plan']==digest(spec)==lock['approval'],'wrong study')
    calls=result['calls']
    require(len(calls)==len(set(calls))<=spec['max_calls'],'over budget')
    require(set(result['results'])=={d+'_'+a for d in spec['domains'] for a in h.METHODS},'missing result')
    checks={d:read(home/'checks'/(d+'_initial.json')) for d in spec['domains'] if 'grade' in result['firsts'][d]}
    fresh=section(spec['fresh'],result,checks)
    history=section(spec['history'],result,checks)
    meters={key:read(home/'calls'/key/'meter.json') for key in calls}
    def cost(ids):
        rows=[meters[i] for i in ids]
        return dict(calls=len(rows),request_seconds=round(sum(x['elapsed_seconds'] for x in rows),4),
                    prompt=sum(x.get('prompt_tokens') or 0 for x in rows),
                    generated=sum(x.get('output_tokens') or 0 for x in rows),
                    flags={i:meters[i]['status'] for i in ids if meters[i]['status']!='OK'})
    budget={a:cost([i for i in calls if i.endswith(('_initial','_'+a))]) for a in h.METHODS}
    require(len({v['calls'] for v in budget.values()})==1,'unequal attempts')
    return dict(plan=result['plan'],summary=digest(result),fresh=fresh,calibration=history,
                coaching=coaching(fresh),usage=cost(calls),charged=budget,
                duration=round((close['ended_ns']-lock['started_ns'])/1e9,3))
