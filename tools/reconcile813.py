"""Offline receipt checks. Operator identity and message order require external evidence."""
from hashlib import sha256
from math import isfinite
import re

from aura import verify813
from aura.engineering import digest, require
from tools import dispatch813 as run, lease_check813


def hexpin(value):
    return type(value) is str and bool(re.fullmatch('[a-f0-9]{64}',value))


def check(report,panel,stage,*,prior=(),votes=None,panel1_votes=None,confirmed_invalid=()):
    """Recheck every receipt. Panel two also needs panel one's original vote bundle.

    confirmed_invalid contains the digests of legacy INVALID_ANSWER rows whose
    charges the operator independently confirmed as final. Never infer finality
    from provisional usage. These are operator reports, not provider invoices.
    """
    require(type(panel) is int and panel in (1,2) and stage in run.STAGES,'unexpected stage')
    require((panel==1 and panel1_votes is None) or
            (panel==2 and type(panel1_votes) is dict),'prior vote history required')
    history=(*prior,report)
    order=[(p,s) for p in (1,2) for s in run.STAGES]
    require(len(history)==order.index((panel,stage))+1,'missing or extra report')
    m=run.manifest()
    confirmed=set(confirmed_invalid)
    salts=set()
    for i,receipt in enumerate(history):
        p,s=order[i]
        bundle=(panel1_votes if p==1 and panel==2 else votes) if s=='repair' else None
        result=_check_one(m,receipt,p,s,history[:i],bundle,confirmed,salts)
    require(stage=='repair' or votes is None,'unexpected disclosures')
    result['history']=digest([history,panel1_votes,votes,sorted(confirmed)])
    return result


def _check_one(m,report,panel,stage,prior,votes,confirmed,salts):
    require(report['run']==run.RUN and report['mode']=='LIVE'
            and type(report['panel']) is int and report['panel']==panel
            and report['stage']==stage and report['manifest']==digest(m)
            and hexpin(report['environment']) and hexpin(report['tip'])
            and all(v['environment']==report['environment'] for v in prior),
            'unexpected stage, manifest or host')
    by_id={k:r for v in prior for k,r in v['rows'].items()}
    if stage=='repair':
        targets=run.allowed(by_id,report['environment'],panel,votes)
        for row in votes.values():
            for reading in row['readings'].values():
                nonce=reading['nonce']
                require(nonce not in salts,'reused reader salt')
                salts.add(nonce)
    else:
        require(votes is None,'unexpected disclosures')
        targets=run.ids(panel)
    rows=report['rows']
    require(all(type(report[k]) is int for k in ('attempts','known_microusd','cumulative_microusd',
                                                  'reserved_unknown_microusd')) and
            report['uncertain']==[] and report['reserved_unknown_microusd']==0 and
            set(rows)=={t+'.'+stage for t in targets} and not set(by_id)&set(rows),
            'missing, extra, repeated or unresolved attempts')
    combined={**by_id,**rows}
    reservations={v['reservation'] for v in combined.values()}
    require(len(reservations)==len(combined)==report['attempts']<=40 and
            all(hexpin(v) for v in reservations),'reservation mismatch')
    for tag in targets:
        key=tag+'.'+stage
        row=rows[key]
        require(type(row['list_price_microusd']) is int,'non-integral charge')
        run.check_usage(row)
        require(row['request']==m['requests'][key]['sha256'] and
                type(row['started']) in (float,int) and isfinite(row['started']) and row['started']>0
                and type(row['elapsed_ms']) is int and row['elapsed_ms']>=0,'request or time mismatch')
        if row['status']=='INVALID_ANSWER':
            require('answer' not in row and 'source_sha256' not in row,'conflicting receipt')
            require(digest(row) in confirmed,'confirm final provider usage for invalid answer')
            continue
        require(row['usage']['output']>0,'answer with no output tokens')
        ans=row['answer']
        if stage=='diagnose':
            require(type(ans) is dict and set(ans)=={'cause','actual','expected','line','distinguishing'}
                    and type(ans['cause']) is str and 0<len(ans['cause'].strip())<=1800,'diagnosis shape')
            expected='EXACT' if run.exact(tag,ans,report['environment']) else 'WRONG'
            require(row['status']==expected,'misgraded prediction')
        else:
            require(set(ans)=={'source'} and type(ans['source']) is str and
                    0<len(ans['source'].encode())<=8192 and row['status']=='INSPECT_SOURCE' and
                    sha256(ans['source'].encode()).hexdigest()==row['source_sha256'],'source mismatch')
    cost=sum(v['list_price_microusd'] for v in combined.values())
    require(cost==report['known_microusd']==report['cumulative_microusd']<=run.CAP and
            (not rows or report['tip']==digest(rows[targets[-1]+'.'+stage])),'total or tip mismatch')
    return dict(panel=panel,stage=stage,calls=len(rows),total_calls=len(combined),microusd=cost,
                elapsed_ms=sum(r['elapsed_ms'] for r in rows.values()),
                status={k:r['status'] for k,r in rows.items()},report=digest(report))


def combine(diagnoses,commits,reveals,*,prior=(),panel1_votes=None,confirmed_invalid=()):
    """Bind both stored commitment maps to the later independently disclosed readings."""
    check(diagnoses,diagnoses['panel'],'diagnose',prior=prior,panel1_votes=panel1_votes,
          confirmed_invalid=confirmed_invalid)
    env=diagnoses['environment']
    required={k.split('.')[0] for k,r in diagnoses['rows'].items() if r['status']=='EXACT'}
    actors={'muse','chatgpt'}
    require(set(commits)==set(reveals)==actors and
            all(set(d[a])==required for d in (commits,reveals) for a in actors),'vote inventory')
    votes={t:dict(commits={a:commits[a][t] for a in actors},readings={a:reveals[a][t] for a in actors})
           for t in sorted(required)}
    nonces=[v['nonce'] for row in votes.values() for v in row['readings'].values()]
    require(len(set(nonces))==len(nonces),'reused reader salt')
    allowed=run.allowed(diagnoses['rows'],env,diagnoses['panel'],votes)
    return votes,allowed


def measure(diagnoses,repairs,votes,tag,inspected_sha256,*,prior=(),panel1_votes=None,
            confirmed_invalid=()):
    """Invoke only after manual inspection. For panel two pass both panel one reports."""
    audit=check(repairs,diagnoses['panel'],'repair',prior=(*prior,diagnoses),votes=votes,
                panel1_votes=panel1_votes,confirmed_invalid=confirmed_invalid)
    require(tag in run.ids(diagnoses['panel']) and tag+'.repair' in repairs['rows'],
            'no repair for this task')
    key=tag+'.repair'
    row=repairs['rows'][key]
    answer=diagnoses['rows'][tag+'.diagnose']['answer']
    env=diagnoses['environment']
    require(tag in run.ids(diagnoses['panel']) and diagnoses['panel']==repairs['panel']
            and repairs['environment']==env and row['status']=='INSPECT_SOURCE'
            and inspected_sha256==row['source_sha256'] and run.decide(tag,answer,env,**votes[tag]),
            'review, environment or inspection missing')
    result=verify813.verify(tag,row['answer']['source'],inspected_sha256)
    supplemental=lease_check813.verify(row['answer']['source'],inspected_sha256) if tag=='state-01' else None
    return dict(id=tag,history=audit['history'],diagnoses=digest(diagnoses),repairs=digest(repairs),
                votes=digest(votes),source=inspected_sha256,result=result,supplemental=supplemental)


def acknowledge(diagnoses,repairs,votes,evidence,lead_digest,*,inspected_sha256=None,
                prior=(),panel1_votes=None,confirmed_invalid=()):
    """The caller must first obtain a separate lead's explicit acknowledgement of this digest."""
    tag=evidence['id']
    require(lead_digest==digest(evidence) and evidence['votes']==digest(votes) and
            evidence['diagnoses']==digest(diagnoses) and evidence['repairs']==digest(repairs) and
            evidence['source']==repairs['rows'][tag+'.repair']['source_sha256'] and
            diagnoses['environment']==repairs['environment'],'unbound evidence or signoff')
    # A digest of claimed PASS counts is not a measurement. Require an independent
    # inspection pin and repeat the actual comparison before calling finish().
    require(hexpin(inspected_sha256) and inspected_sha256==evidence['source'],
            'independent source inspection required')
    measured=measure(diagnoses,repairs,votes,tag,inspected_sha256,prior=prior,
                     panel1_votes=panel1_votes,confirmed_invalid=confirmed_invalid)
    require(digest(measured)==lead_digest,'fresh comparison differs from acknowledged evidence')
    if tag=='state-01':
        require(measured['supplemental']['status']=='PASS',
                'supplemental lease check contradicts approval')
    plan=run.hand.plan_for(tag,diagnoses['environment'])
    return run.hand.finish(plan,diagnoses['rows'][tag+'.diagnose']['answer'],**votes[tag],
                           source=repairs['rows'][tag+'.repair']['answer']['source'],
                           verification=measured['result'])
