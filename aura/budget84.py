"""Identical arm budgets with turn-level accounting. Unknown cost remains unknown."""
from .engineering import require
from . import providers
from .label84 import PROFILE, schema
from .engineering import digest
from math import isfinite

ARMS={'solo':('diagnosis','whole'),'hybrid':('a','b','d')}

def decode(raw):
    reply=providers._decode(raw)
    require(reply['model']==PROFILE['model'] and not reply.get('remote_model') and not reply.get('remote_host')
            and reply['done'] is True and reply['done_reason']=='stop' and not reply.get('error')
            and reply.get('message',{}).get('role')=='assistant','incomplete or wrong provider response')
    p,g=reply['prompt_eval_count'],reply['eval_count']
    require(type(p) is type(g) is int and 0<p<=3584 and 0<g<=512,'invalid usage')
    return p,g,providers._decode(providers._content(reply,'ollama'))

def usage(rows,live):
    require(len(rows)<=4,'too many requests')
    totals={}
    for k,cap in [('prompt',3584),('generated',512)]:
        values=[row[k] for row in rows]
        require(all((v is None and (not live or r['status']!='OK')) or
                    (live and type(v) is int and 0<v<=cap) for v,r in zip(values,rows,strict=True)),
                'invalid metering')
        totals[k]=None if not live or None in values else sum(values)
    return dict(calls=len(rows) if live else 0,requests=len(rows),**totals)

def reserve(arm,role,turn,rows,elapsed,body,live):
    require(arm in ARMS and role in ARMS[arm] and type(turn) is int and turn in (1,2),'unexpected call')
    require(type(elapsed) in (int,float) and isfinite(elapsed) and 0<=elapsed<1200,'elapsed budget')
    usage(rows,live)
    require(len(rows)<4 and all(row['status']=='OK' and row['decision'] in
            ('PUBLIC_REJECT','ACCEPT','INDEPENDENT_REJECT') and all(type(row[x]) in (int,float) and isfinite(row[x]) for x in ['seconds','timeout'])
            and 0<row['seconds']<=row['timeout']<=300
            for row in rows),'call budget or unknown previous outcome')
    require(sum(r['seconds'] for r in rows)<=elapsed+0.001,'inconsistent prior clock')
    seen={}
    corrections=0
    for row in [*rows,dict(role=role,turn=turn)]:
        key=row['role']
        require(key in ARMS[arm] and type(row['turn']) is int and row['turn']==1+int(key in seen)
                and (not seen or ARMS[arm].index(key)>=ARMS[arm].index(next(reversed(seen)))),'turn order')
        if key in seen:
            require(seen[key]['turn']==1 and seen[key]['decision']=='PUBLIC_REJECT','unearned correction')
            corrections+=1
        if key=='whole': require(seen.get('diagnosis',{}).get('decision')=='ACCEPT','unverified diagnosis')
        if key=='b':require('a' in seen and (seen['a']['decision']!='PUBLIC_REJECT' or seen['a']['turn']==2),'missing sibling or correction')
        if key=='d':require(all(seen.get(k,{}).get('decision')=='ACCEPT' for k in 'ab'),'missing helpers')
        seen[key]=row
    require(corrections<=(1 if arm=='hybrid' else 2),'correction cap')
    req=providers._decode(body)
    require(req['model']==PROFILE['model'] and req['stream'] is False and
            digest(req['options'])==digest(dict(temperature=0,num_thread=4,num_predict=512))
            and digest(req['format'])==digest(schema(role))
            and set(req)=={'model','stream','options','format','messages'}
            and [r['role'] for r in req['messages']]==['system','user'],'wrong provider settings')
    # The frozen local byte-pair tokenizer consumes at most one token per UTF-8
    # byte of message content. Reserve a further 256 for both chat wrappers.
    bound=256+sum(len(m['content'].encode()) for m in req['messages'])
    require(bound<=3584,'input reserve exhausted')
    return min(300,1200-elapsed)

def rollup(rows,live):
    totals=usage(rows,live)
    return {role:dict(all_turns=usage([r for r in rows if r['role']==role],live),
                      last_turn=usage([r for r in rows if r['role']==role][-1:],live))
            for role in sorted(set(r['role'] for r in rows))}|{'all':totals}
