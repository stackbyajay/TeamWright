"""A full verified integration is the unit of success, including flagged attempts in denominators."""
from collections import Counter
import re
from .trace66 import read,sha
from aura import evidence79 as h
from aura.engineering import digest,require


def coaching(fresh,history):
    pairs={}
    for group,block in [('fresh',fresh),('history',history)]:
        a,b=(set(block['wins'][m]) for m in h.ARMS)
        pairs[group]=dict(fixed_only=sorted(a-b),dynamic_only=sorted(b-a),shared=sorted(a&b))
    score=bool(len(fresh['wins']['dynamic'])>len(fresh['wins']['fixed'])
               and pairs['fresh']['dynamic_only'] and pairs['history']['dynamic_only'])
    return dict(pairs=pairs,qualified=score,t9=1+int(score))


def section(cases,result):
    wins={a:[] for a in h.ARMS}
    reasons={a:Counter() for a in h.ARMS}
    stats={}
    for arm in h.ARMS:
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
                counts['public_only']+=int(not row['failed'] and row['passed']<h.TOTALS[d])
            if passed:
                require(all(type(row.get(k)) is str and re.fullmatch(r'[a-f0-9]{64}',row[k])
                            for k in ('answer','source','candidate','proof','handoff','queue_plan','route'))
                        and type(row['passed']) is int and row['passed']==h.TOTALS[d]
                        and all(type(row[k]) is int and row[k]==0 for k in ('lost_seed','lost_draft'))
                        and row['first_fixed'] is True and row['failed']==[],'not an admissible pass')
                wins[arm].append(d)
        stats[arm]={k:counts[k] for k in ('executable','regressed','first_fixed','public_pass','public_only')}
    return dict(cases=cases,wins=wins,stats=stats,reasons={k:dict(v) for k,v in reasons.items()})


def summarize(home):
    spec=read(home/'plan.json')
    result=read(home/'summary.json')
    lock=read(home/'lock.json')
    close=read(home/'closed.json')
    require(digest(result)==close['summary'] and result['plan']==digest(spec)==lock['approval'] and
            result['routes']==digest(read(home/'routes.json')),'wrong comparison')
    calls=result['calls']
    require(calls==[d+'_'+a for d in h.DOMAINS for a in h.ORDER[d]]
            and len(calls)==len(set(calls))==16 and set(result['results'])==set(calls),'missing attempts')
    for key in calls:
        row=result['results'][key]
        if row['reason']!='VERIFIED':continue
        d=row['domain']
        text=home/'answers'/(key+'.txt')
        built=home/'candidates'/(key+'.txt')
        accepted=home/'accepted'/(key+'.txt')
        raw=h.build(d,text.read_text())
        proof=read(home/'checks'/(key+'.json'))
        require(sha(text)==row['answer'] and sha(built)==sha(accepted)==row['source']
                and built.read_bytes()==raw.encode('ascii') and digest(proof)==row['proof']
                and digest({d+'.py':h.routine(d,raw)})==row['candidate']
                and h.classify(d,spec['drafts'][d],raw,proof)=='PASS','changed winning evidence')
    meters={k:read(home/'calls'/k/'meter.json') for k in calls}
    def cost(ids):
        return dict(calls=len(ids),prompt=sum(meters[k].get('prompt_tokens') or 0 for k in ids),
                    generated=sum(meters[k].get('output_tokens') or 0 for k in ids),
                    request_seconds=round(sum(meters[k]['elapsed_seconds'] for k in ids),4),
                    flags={k:meters[k]['status'] for k in ids if meters[k]['status']!='OK'})
    fresh=section(h.FRESH,result)
    history=section(h.HISTORY,result)
    return dict(plan=result['plan'],summary=digest(result),fresh=fresh,history=history,
                coaching=coaching(fresh,history),usage=cost(calls),
                charged={a:cost([k for k in calls if k.endswith('_'+a)]) for a in h.ARMS},
                duration=round((close['ended_ns']-lock['started_ns'])/1e9,3))
