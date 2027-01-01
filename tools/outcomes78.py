"""Count each task once per method. Catalog hits never enter the paired comparison."""
from collections import Counter
from .trace66 import read
from aura import reconstruct78 as h
from aura.engineering import digest,require

def coaching(fresh,history):
    differences={}
    for key,block in [('fresh',fresh),('history',history)]:
        wins=block['wins']
        differences[key]=sorted(set(wins['blind'])-set(wins['visible']))
    qualified=bool(differences['fresh'] and differences['history']
                   and len(fresh['wins']['blind'])>len(fresh['wins']['visible']))
    return dict(blind_only=differences,qualified=qualified,t9=1+int(qualified))


def section(cases,arms,result):
    wins={a:[] for a in arms}
    reasons={a:Counter() for a in arms}
    stats={}
    for arm in arms:
        counts=Counter()
        for d in cases:
            row=result['results'][d+'_'+arm]
            require(row['method']==arm and row['domain']==d,'wrong attribution')
            reasons[arm][row['reason']]+=1
            passed=row['reason']=='VERIFIED'
            require(passed==(row['outcome']=='PASS')==(row['queue']=='READY_FOR_REVIEW')
                    ==(row['integration']=='PASS'),'unjoined repair')
            if 'proof' in row:
                counts['executable']+=1
                counts['regressed']+=int(bool(row['lost_seed'] or row['lost_draft']))
                counts['first_fixed']+=int(row['first_fixed'])
                counts['public_pass']+=int(not row['failed'])
                counts['hidden_failure']+=int(not row['failed'] and row['passed']<h.TOTALS[d])
            if passed:
                require(row['passed']==h.TOTALS[d] and row['lost_seed']==row['lost_draft']==0 and
                        row['first_fixed'] and not row['failed'],'not an admissible pass')
                wins[arm].append(d)
        stats[arm]={key:counts[key] for key in ('executable','regressed','first_fixed','public_pass','hidden_failure')}
    return dict(cases=cases,wins=wins,stats=stats,reasons={k:dict(v) for k,v in reasons.items()})


def summarize(home):
    spec=read(home/'plan.json')
    result=read(home/'summary.json')
    lock=read(home/'lock.json')
    close=read(home/'closed.json')
    require(digest(result)==close['summary'] and result['plan']==digest(spec)==lock['approval'] and
            result['routes']==digest(read(home/'routes.json')),'wrong comparison')
    roles=[d+'_'+a for d in h.DOMAINS for a in h.ORDER[d]]
    calls=result['calls']
    require(calls==[r for r in roles if not r.endswith('_reuse')] and len(calls)==len(set(calls))==24 and
            set(result['results'])==set(roles),'missing or unapproved attempts')
    meters={k:read(home/'calls'/k/'meter.json') for k in calls}
    def cost(ids):
        return dict(calls=len(ids),prompt=sum(meters[k].get('prompt_tokens') or 0 for k in ids),
                    generated=sum(meters[k].get('output_tokens') or 0 for k in ids),
                    request_seconds=round(sum(meters[k]['elapsed_seconds'] for k in ids),4),
                    flags={k:meters[k]['status'] for k in ids if meters[k]['status']!='OK'})
    fresh=section(h.FRESH,h.ARMS,result)
    history=section(h.HISTORY,h.ARMS,result)
    reuse=section(h.REUSE,['reuse'],result)
    return dict(plan=result['plan'],summary=digest(result),fresh=fresh,history=history,reuse=reuse,
                coaching=coaching(fresh,history),usage=cost(calls),
                charged={a:cost([k for k in calls if k.endswith('_'+a)]) for a in h.ARMS},
                duration=round((close['ended_ns']-lock['started_ns'])/1e9,3))
