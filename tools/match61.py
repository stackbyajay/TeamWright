"""TeamWright 0.6.1 through 0.6.4. Portable diagnosis gate, bounded calls, and exact offline replay.

The provider sees just one message per call. Private tests and expected diagnosis
fields are never included. Keep the public packet and external receipts pinned.
"""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import sys
import time

MODELS={'3b':'qwen2.5-coder:3b','7b':'qwen2.5-coder:7b','gemini':'gemini-3.5-flash-lite'}
LOCAL={'3b':'f72c60cabf6237b07f6e632b2c48d533cef25eda2efbd34bed21c5e9c01e6225',
       '7b':'dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364'}
LIMITS={'diagnosis':[3072,256,300],'repair':[3072,512,600]}
USD_NANO_LIMIT=20_000_000
ACK='MUSE_ONLY_CONFIRMED_TW061_STANDARD_020'
JOB='tw-061-diagnose-01'
KEYS=('fifo','relay','meter')
JOB64='tw-064-blocks-01'
ORDER64=('predict-blocks','measured-blocks')
TASKS64='739841e38542c195d09f0575ed75158cbcac071106dc8c73dc4c7145e432375b'
LINK64='313ba22a8a42f386b8857b2ba233e40d2a51d7be13ce501c923462171004f2f7'
PACK63='a8e7a9f08284fd006436642e48af68a00f4ab41adc919531f15bf52a91a46555'
CODE63='3ec554b9a08491793feafe1331bde2ebb1724fd649b4d521adf37fc7e3125290'
JOB63='tw-063-state-01'
ORDER63=('predict-tank','tool-streak','predict-lockout','tool-tank','predict-streak','tool-lockout')
TASKS63='bd74dbe140c1fc5a014e863d5e1842a2d9c7d73dfcefca74fd4fa60119c41885'
PACK62='db52802e7689be6439f22a7bb32b522746afaf6ce25b7446ebdc7400c825eb98'
CODE62='84f67ca9beaa71266349472c042247b377580a5d53a9437a817121dd67ed01fe'
JOB62='tw-062-traces-01'
ACK62='MUSE_ONLY_TW062_STANDARD_025'
ORDER62=('plain-energy','trace-pulses','plain-slew','trace-energy','plain-pulses','trace-slew')
CAP62=25_000_000
# Binds both arms, proof commitments and trace values to the reviewed challenge.
TASKS62='0a345ec07223532f4e3325e12969b44a2a2fd00aa7ed715282b45e13b42cbf3c'
# The published job is immutable. Its exact packet can be replayed but never
# dispatched by the revised collector, even with the old confirmation.
FROZEN_PACK='a1f275ca2a981c3912729368be4fb127c36c265f15d23565ee7717344a2be821'
FROZEN_CODE='57ea386cd87bb9a24c48ac55e0d13a099a7356b05fbeedba3c7aecdf37d4fcc1'
POLICY='flag-and-continue-v1'


class RateLimited(ValueError):
    """The provider declined this request. No additional probe or retry."""


def new_job(job):
    return type(job) is str and job!=JOB and re.fullmatch('tw-[a-z0-9-]{1,60}',job) is not None



def check(ok,why='incorrect record'):
    if not ok:
        raise ValueError(why)

def _object(pairs):
    out=dict(pairs)
    check(len(out)==len(pairs),'duplicate field')
    return out

def decode(text):
    return json.loads(text,object_pairs_hook=_object,parse_constant=lambda _:check(False))

def encoded(data):
    return json.dumps(data,sort_keys=True,allow_nan=False,separators=(',',':')).encode()

def digest(data):
    return hashlib.sha256(encoded(data)).hexdigest()

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def gate(task,text):
    """Only an exact typed answer linked to this observed fault unlocks repair."""
    try:
        if type(text) is not str:
            return False
        d=decode(text)
        if task.get('case64')=='blocks':
            return (type(d) is dict and set(d)=={'cause','block','local','expected','probe'}
                    and type(d['cause']) is str and d['cause'] in ('A','B','C','D')
                    and all(type(d[k]) is int and d[k]>=0 for k in ('block','local','expected','probe'))
                    and d['block']<len(task['actual']) and d['local']<task['probe'][1]
                    and d['expected']<len(task['probe'][0]) and d['probe']<len(task['test'][0])
                    and digest(d) in task['accepted'])
        if 'checks' in task and 'state' not in task:
            return (type(d) is dict and d.keys()=={'line','cause','check'}
                    and type(d['line']) is int and 0<d['line']<=len(task['source'].splitlines())
                    and type(d['cause']) is str and d['cause'] in ('A','B','C','D')
                    and type(d['check']) is str and d['check'] in ('P','Q','R')
                    and digest(d) in task['accepted'])
        return (type(d) is dict and d.keys()=={'line','tick','observed','expected','cause'}
            and all(type(d[k]) is int for k in ('line','tick','observed','expected'))
            and d['line']>0 and d['tick']>=0 and d['expected']!=d['observed']
            and ('state' not in task or (d['line']<=len(task['source'].splitlines())
                 and d['tick']<len(task['probe'][0]) and min(d['observed'],d['expected'])>=0))
            and type(d['cause']) is str and d['cause'] in ('A','B','C','D')
            and digest(d) in task['accepted'])
    except (ValueError,RecursionError,TypeError):
        return False

def state_protocol():
    # Historical single-file collectors do not require the local experiment.
    if str(Path(__file__).resolve().parent) not in sys.path:
        sys.path.insert(0,str(Path(__file__).resolve().parent))
    import state63
    check(Path(state63.__file__).resolve()==Path(__file__).resolve().with_name('state63.py'),
          'wrong state protocol')
    return state63

def prompt(task,stage,diagnosis=None):
    if task.get('case64')=='blocks':
        if str(Path(__file__).resolve().parent) not in sys.path:
            sys.path.insert(0,str(Path(__file__).resolve().parent))
        import block64
        check(Path(block64.__file__).resolve()==Path(__file__).resolve().with_name('block64.py'),
              'wrong recovery protocol')
        verified=None
        if stage=='repair':
            check(gate(task,diagnosis),'unverified diagnosis')
            verified=decode(diagnosis)
        return block64.prompt(task,stage,verified)
    if 'state' in task:
        verified=None
        if stage=='repair':
            check(gate(task,diagnosis),'unverified diagnosis')
            verified=decode(diagnosis)
        return state_protocol().prompt(task,stage,verified)
    rows=task['source'].splitlines()
    code='\n'.join(f'{i}|{s}' for i,s in enumerate(rows,1))
    given=task['spec'].strip()+'\nFaulty Python (line numbers are labels):\n'+code
    given+='\nTrace input arguments: '+repr(tuple(task['probe']))
    options='\n'.join(k+') '+task['causes'][k] for k in 'ABCD')
    if 'checks' in task:
        if stage=='diagnosis':
            trace=task.get('trace')
            if trace is not None:
                given+=('\nExecution evidence (tick counts from zero):'
                        +'\nActual output: '+repr(trace['actual'])
                        +'\nRequired output: '+repr(trace['expected'])
                        +'\nFirst mismatch at tick '+str(trace['tick'])+
                         ', observed '+str(trace['actual'][trace['tick']])+
                         ', required '+str(trace['expected'][trace['tick']])+'.')
            checks='\n'.join(k+') '+repr(tuple(task['checks'][k])) for k in 'PQR')
            return (given+'\nExactly one statement is faulty. Which numbered statement causes '
                    'the first wrong output? Select the explanation that accounts for it.\n'
                    +options+'\nWhich ONE additional input also exposes this same bug?\n'+checks+
                    '\nReturn ONLY a JSON object with exactly three keys: line (integer, 1-based '
                    'faulty line), cause (one letter A to D), check (one letter P to R). '
                    'No other fields, no code or commentary.')
        check(stage=='repair' and gate(task,diagnosis),'unverified diagnosis')
        answer=decode(diagnosis)
        # Keep the fix request identical across conditions. Supply only the
        # worker's verified structured diagnosis. No other worker history.
        return (given+'\nVerified fault at line '+str(answer['line'])+': '
                +task['causes'][answer['cause']]+'\nAnother failing input: '
                +repr(tuple(task['checks'][answer['check']]))+
                '\nCorrect the function for all valid inputs. Keep its name and parameter names. '
                'Use plain unannotated Python, integer arithmetic and loops. No imports, helpers, '
                'tests or markdown. Return ONLY a JSON object with one key "source" containing '
                'the complete Python function including def.')
    if stage=='diagnosis':
        return (given+'\nTrace the faulty code and the specification on this input. Find the FIRST '
                'wrong output. Choose the cause of this divergence and the numbered faulty operation.\n'
                +options+'\nReturn only JSON with these exact keys: line (1-based faulty statement), '
                'tick (0-based first wrong output index), observed (integer at that index from '
                'the faulty code), expected (integer required there), cause (one letter A to D). '
                'Use integer numbers, no strings except the letter. No fix or explanation.')
    check(stage=='repair' and gate(task,diagnosis),'unverified diagnosis')
    return (given+'\nVerified first divergence: '+encoded(decode(diagnosis)).decode()+
            '\nCause: '+task['causes'][decode(diagnosis)['cause']]+
            '\nCorrect the entire function for all valid inputs. Preserve its signature. '
            'Use plain unannotated Python with integer arithmetic, loops and builtins. '
            'Permitted methods: append, extend, copy. No imports, helpers, tests or markdown. '
            'Return only JSON with one key "source" containing the entire function including def.')

def payload(mode,message,n):
    if mode=='gemini':
        return dict(contents=[dict(role='user',parts=[dict(text=message)])],
           generationConfig=dict(temperature=0,maxOutputTokens=n,responseMimeType='application/json',
                                 thinkingConfig=dict(thinkingLevel='MINIMAL')),serviceTier='standard')
    return dict(model=MODELS[mode],messages=[dict(role='user',content=message)],
                options=dict(seed=61,num_thread=4,num_ctx=4096,num_predict=n,temperature=0),
                format='json',stream=False,keep_alive='5m')

def check_local(mode):
    def get(path):
        c=http.client.HTTPConnection('127.0.0.1',11555,timeout=6)
        try:
            c.request('GET',path)
            res=c.getresponse()
            check(res.status==200)
            return decode(res.read(2000000))
        finally:
            c.close()
    check(get('/api/version')['version']=='0.40.26','wrong runtime')
    matches=[m for m in get('/api/tags')['models'] if m['name']==MODELS[mode]]
    check(len(matches)==1 and matches[0]['digest']==LOCAL[mode] and
          matches[0]['details']['quantization_level']=='Q4_K_M' and not
          (matches[0].get('remote_model') or matches[0].get('remote_host')),'wrong model')

def request(mode,data,seconds):
    """No automatic retries or redirects. A request reservation is durable before entry."""
    key=None
    headers={'Content-Type':'application/json'}
    if mode=='gemini':
        check(os.environ.get('TEAMWRIGHT_061')==ACK or os.environ.get('TEAMWRIGHT_062')==ACK62,
              'operator confirmation missing')
        key=os.environ.get('GEMINI_API_KEY')
        check(key and key.isascii() and key.isprintable() and not any(c.isspace() for c in key))
        headers['x-goog-api-key']=key
        con=http.client.HTTPSConnection('generativelanguage.googleapis.com',timeout=seconds)
        path='/v1beta/models/'+MODELS[mode]+':generateContent'
    else:
        con=http.client.HTTPConnection('127.0.0.1',11555,timeout=seconds)
        path='/api/chat'
    def expire(*args):
        raise TimeoutError('terminal deadline')
    old=signal.signal(signal.SIGALRM,expire)
    try:
        signal.setitimer(signal.ITIMER_REAL,seconds)
        con.request('POST',path,encoded(data),headers)
        resp=con.getresponse()
        if resp.status==429:
            raise RateLimited('provider HTTP 429')
        check(resp.status==200,'provider HTTP '+str(resp.status))
        buf=resp.read(1048577)
        check(len(buf)<=1048576 and resp.length in (None,0),'bad response size')
        raw=decode(buf)
        check(not key or key.encode() not in encoded(raw),'unexpected response')
        return raw
    finally:
        signal.setitimer(signal.ITIMER_REAL,0)
        signal.signal(signal.SIGALRM,old)
        con.close()

def number(v,minimum=0):
    check(type(v) is int and v>=minimum,'invalid counter')
    return v

def parse(mode,r):
    check(type(r) is dict and 'error' not in r and len(encoded(r))<=1048576)
    if mode!='gemini':
        check(r.get('model')==MODELS[mode] and not (r.get('remote_model') or r.get('remote_host')))
        check(r.get('done') is True and r.get('truncated',False) is False and
              r.get('done_reason') in ('stop','length'),'incomplete generation')
        cut=r['done_reason']=='length'
        m=r['message']
        check(m.get('role')=='assistant' and not m.get('thinking') and not m.get('refusal')
              and 'tool_calls' not in m and 'tool_calls' not in r and 'function_call' not in m)
        text=m['content']
        inp=number(r['prompt_eval_count'],1)
        check(number(r['prompt_eval_cached_count'])<=inp)
        out=number(r['eval_count'],1)
        thoughts=cost=0
    else:
        check(r.get('modelVersion')==MODELS[mode] and not r.get('promptFeedback',{}).get('blockReason'))
        candidates=r['candidates']
        check(type(candidates) is list and len(candidates)==1)
        one=candidates[0]
        check(one.get('finishReason') in ('STOP','MAX_TOKENS'))
        cut=one['finishReason']=='MAX_TOKENS'
        obj=one.get('content',{})
        check(obj.get('role','model')=='model')
        parts=obj.get('parts',[])
        check(type(parts) is list and (parts or cut) and all(type(p) is dict and
              p.keys()<={'text','thought','thoughtSignature'} and p.get('thought',False) is False
              and type(p.get('text')) is str for p in parts))
        text=''.join(p['text'] for p in parts)
        u=r['usageMetadata']
        inp=number(u['promptTokenCount'],1)
        thoughts=number(u.get('thoughtsTokenCount',0))
        out=number(u.get('candidatesTokenCount',0))+thoughts
        check(out>0 and number(u['totalTokenCount'])==inp+out and
              number(u.get('cachedContentTokenCount',0))<=inp and number(u.get('toolUsePromptTokenCount',0))==0
              and u.get('serviceTier','standard') in ('standard','STANDARD','SERVICE_TIER_UNSPECIFIED'))
        cost=300*inp+2500*out
    check(type(text) is str and (cut or text.strip()))
    return ('' if cut else text),dict(input=inp,output=out,thoughts=thoughts,nusd=cost,truncated=cut)

def write(path,data):
    with path.open('xb') as f:
        f.write(encoded(data))
        f.flush()
        os.fsync(f.fileno())
    fd=os.open(path.parent,os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)

def config(pack,mode):
    blob=pack.read_bytes()
    obj=decode(blob)
    pack_id=hashlib.sha256(blob).hexdigest()
    current=sha(Path(__file__))
    job=obj['job']
    if job==JOB64:
        check(mode=='7b','only the approved local 7B model is eligible')
        protocol=sha(Path(__file__).resolve().with_name('block64.py'))
        check(set(obj)=={'job','version','collector','protocol','order','tasks','limits','handoff'}
              and encoded(obj)==blob and obj['version']=='0.6.4'
              and obj['collector']==current and obj['protocol']==protocol
              and obj['order']==list(ORDER64) and obj['handoff']==LINK64
              and digest(obj['limits'])==digest(LIMITS)
              and set(obj['tasks'])==set(ORDER64) and digest(obj['tasks'])==TASKS64,
              'unrecognized audio recovery')
        return obj,dict(job=job,pack=pack_id,model=MODELS[mode],mode=mode,
            version='0.6.4',local_digest=LOCAL[mode],limit=LIMITS,order=obj['order'],
            cap_nusd=0,policy=POLICY,protocol=protocol,handoff=obj['handoff'])
    if job==JOB63:
        check(mode in LOCAL, '0.6.3 is local only')
        protocol=sha(Path(__file__).resolve().with_name('state63.py'))
        check(set(obj)=={'job','version','collector','protocol','order','tasks','limits'}
              and encoded(obj)==blob and obj['version']=='0.6.3'
              and obj['collector']==(CODE63 if pack_id==PACK63 else current)
              and obj['protocol']==protocol and obj['order']==list(ORDER63) and digest(obj['limits'])==digest(LIMITS)
              and set(obj['tasks'])==set(ORDER63) and digest(obj['tasks'])==TASKS63,
              'unrecognized state study')
        return obj,dict(job=job,pack=pack_id,model=MODELS[mode],mode=mode,
            version='0.6.3',local_digest=LOCAL[mode],limit=LIMITS,order=obj['order'],
            cap_nusd=0,policy=POLICY,protocol=protocol)
    if job==JOB62:
        check(set(obj)=={'job','version','collector','order','tasks','limits'} and
              encoded(obj)==blob and mode in MODELS and obj['version']=='0.6.2'
              and obj['collector']==(CODE62 if pack_id==PACK62 else current)
              and obj['order']==list(ORDER62) and digest(obj['limits'])==digest(LIMITS)
              and set(obj['tasks'])==set(ORDER62) and digest(obj['tasks'])==TASKS62,
              'unrecognized execution study')
        for key in ORDER62:
            task=obj['tasks'][key]
            check(('trace' in task)==key.startswith('trace-'),'misplaced trace')
            check(len(prompt(task,'diagnosis').encode())+128<=LIMITS['diagnosis'][0])
        return obj,dict(job=job,pack=pack_id,model=MODELS[mode],mode=mode,
            version='0.6.2',local_digest=LOCAL.get(mode),limit=LIMITS,order=obj['order'],
            cap_nusd=CAP62 if mode=='gemini' else 0,policy=POLICY)
    check(mode in MODELS and ((job==JOB and pack_id==FROZEN_PACK) or new_job(job))
          and obj['collector']==(FROZEN_CODE if pack_id==FROZEN_PACK else current)
          and obj['version']=='0.6.1' and digest(obj['limits'])==digest(LIMITS),'wrong public pack')
    check(obj['order']==[k for k in KEYS if k in obj['tasks']] and
          len(obj['order'])==len(obj['tasks']) in (2,3),'expected two or three projects')
    for name in obj['order']:
        task=obj['tasks'][name]
        check(set(task)=={'spec','source','probe','causes','accepted'},'wrong legacy task')
        check(type(task['accepted']) is list and 0<len(task['accepted'])<=10 and
              all(type(h) is str and len(h)==64 for h in task['accepted']))
        if new_job(job):
            # A large prompt is a task-level decision for new plans. The
            # actual prompt is measured before each reservation below.
            continue
        check(len(prompt(task,'diagnosis').encode())+128<=LIMITS['diagnosis'][0])
        # Conservative allowance for the repair header and compact verified integer fields.
        check(len(task['source'].encode())+len(task['spec'].encode())+
              len(repr(task['probe']).encode())+len(task['source'].splitlines())*6+
              max(len(x.encode()) for x in task['causes'].values())+900<=LIMITS['repair'][0],
              'repair may exceed budget')
    plan=dict(job=job,pack=pack_id,model=MODELS[mode],mode=mode,
        version='0.6.1',local_digest=LOCAL.get(mode),limit=LIMITS,order=obj['order'],
        cap_nusd=USD_NANO_LIMIT if mode=='gemini' else 0)

    if new_job(job):
        plan['policy']=POLICY
    return obj,plan


def destination(pack,mode,root,plan):
    check(plan['pack'] not in (PACK62,PACK63),'published collector is replay-only')
    if plan['job']==JOB62 and mode=='gemini':
        check(not pack.is_symlink() and not root.is_symlink() and root.name=='records-062' and
              root.parent.resolve()==pack.resolve().parent==Path(__file__).resolve().parent,'wrong Gemini destination')
        raise ValueError('published paid study is replay-only')


def permit(pack,mode,root):
    _,plan=config(pack,mode)
    check(new_job(plan['job']),'published collector is replay-only')
    destination(pack,mode,root,plan)
    return digest([plan,str(root.resolve())])

def _inventory(root):
    files=list(root.iterdir())
    check(not root.is_symlink() and all(x.is_file() and not x.is_symlink() for x in files))
    return {x.name:sha(x) for x in files}

def breakdown(mode,raw,stats,elapsed):
    """Measured contributions only. Unknown provider internals stay unknown."""
    data=dict(prompt_tokens=stats['input'],visible_tokens=stats['output']-stats['thoughts'],
              thought_tokens=stats['thoughts'])
    if mode=='gemini':
        data.update(prompt_nusd=300*stats['input'],
                    visible_nusd=2500*data['visible_tokens'],
                    thought_nusd=2500*stats['thoughts'])
    else:
        fields={'load_ns':'load_duration','prompt_ns':'prompt_eval_duration',
                'generation_ns':'eval_duration'}
        parts={k:raw.get(v) for k,v in fields.items()}
        if all(type(v) is int and 0<=v<=elapsed for v in parts.values()):
            remainder=elapsed-sum(parts.values())
            if remainder>=0:
                data.update(**parts,unattributed_ns=remainder)
    return data


def _run(pack,mode,root,approval=None,closure=None):
    replay=closure is not None
    check(replay==(approval is None),'choose collection or replay')
    if replay:
        check(sha(root/'closed.json')==closure,'unknown external receipt')
    obj,plan=config(pack,mode)
    fingerprint=digest(plan)
    continuing='policy' in plan
    code=sha(Path(__file__))
    check(code==obj['collector'] or (replay and plan['pack'] in (FROZEN_PACK,PACK62,PACK63)),
          'published collector is replay-only')
    if not replay:
        check(continuing,'published collector is replay-only')
        destination(pack,mode,root,plan)
        check(approval==digest([plan,str(root.resolve())]),'wrong approval')
        if mode=='gemini':
            if continuing:
                check(os.environ.get('TEAMWRIGHT_LIMIT_RELEASE')==approval,
                      'Muse must confirm this new job and destination')
            ack=(os.environ.get('TEAMWRIGHT_062')==ACK62 if plan['job']==JOB62 else
                 os.environ.get('TEAMWRIGHT_061')==ACK)
            check(ack and os.environ.get('GEMINI_API_KEY'),
                  'Muse must confirm pricing, quota and owner permission')
        root.mkdir(mode=0o700)
    ledger={}
    totals=dict(input=0,output=0,thoughts=0,nusd=0,calls=0)
    events=[]
    hold=None
    if continuing:
        totals['unmetered']=0
    origin=time.monotonic_ns()
    last=0
    last_start=None
    def intact():
        check(sha(pack)==plan['pack'] and sha(Path(__file__))==code,'changed inputs')
        if plan['job']==JOB64:
            check(sha(Path(__file__).resolve().with_name('block64.py'))==plan['protocol'],
                  'changed recovery protocol')
        if plan['job']==JOB63:
            check(sha(Path(__file__).resolve().with_name('state63.py'))==plan['protocol'],'changed state protocol')
        if not replay:
            check(_inventory(root)==ledger,'changed evidence')
    def put(filename,data):
        p=root/filename
        if not replay:
            write(p,data)
        check(p.read_bytes()==encoded(data),'mismatched record '+filename)
        ledger[filename]=sha(p)
    def dispatch(name,stage,solution=None):
        nonlocal last,last_start,hold
        tag=name+'.'+stage
        msg=prompt(obj['tasks'][name],stage,solution)
        limit,n,seconds=LIMITS[stage]
        bound=len(msg.encode())+128
        check(totals['calls']<2*len(plan['order']))
        flags=[]

        def flag(reason,metric=None,actual=None,ceiling=None):
            row=dict(reason=reason)
            if metric:
                row.update(metric=metric,actual=actual,limit=ceiling,
                           excess=None if actual is None else max(0,actual-ceiling))
            flags.append(row)

        def finish(action,text='',usage=None):
            event=dict(project=name,stage=stage,action=action,reasons=flags,
                       meter=usage,study=fingerprint)
            put(tag+'.limits.json',event)
            intact()
            events.append(event)
            if not replay:
                print(json.dumps(event,sort_keys=True),file=sys.stderr,flush=True)
            return text,dict(usage or {},action=action)

        if continuing:
            if hold:
                flag(hold)
                return finish('SKIP_PROVIDER')
            if bound>limit or bound+n>4096:
                flag('PROMPT_RESERVATION_TOO_LARGE','input_bound',bound,min(limit,4096-n))
                return finish('SKIP_STAGE')
        check(bound<=limit and bound+n<=4096)
        if mode=='gemini':
            needed=limit*300+n*2500
            remaining=plan['cap_nusd']-totals['nusd']
            if continuing and needed>remaining:
                # A smaller independent request may still fit. No actual
                # spend is attributed to a reservation that was refused.
                flag('INSUFFICIENT_BUDGET','reservation_nusd',needed,remaining)
                return finish('SKIP_STAGE')
            check(needed<=remaining,'paid cap')
            if not replay and last_start is not None:
                time.sleep(max(0,11-(time.monotonic_ns()-origin-last_start)/1e9))
        elif not replay:
            check_local(mode)
        intact()
        data=payload(mode,msg,n)
        put(tag+'.start',dict(request=data,bound=bound,limits=LIMITS[stage],study=fingerprint,
                              gate=ledger.get(name+'.gate')))
        intact()
        if replay:
            rec=decode((root/(tag+'.reply')).read_bytes())
            start,end=rec['start'],rec['end']
            if continuing and 'failure' in rec:
                check(rec['failure'] in ('TIMEOUT','RATE_LIMIT'))
                response=dict(failure=rec['failure'])
            else:
                response=dict(raw=rec['raw'])
        else:
            start=time.monotonic_ns()-origin
            try:
                response=dict(raw=request(mode,data,seconds))
            except (TimeoutError,RateLimited) as exc:
                if not continuing:
                    raise
                response=dict(failure='TIMEOUT' if isinstance(exc,TimeoutError) else 'RATE_LIMIT')
            end=time.monotonic_ns()-origin
        put(tag+'.reply',dict(start=start,end=end,**response))
        intact()
        check(last<=number(start)<number(end),'duration')
        check(mode!='gemini' or last_start is None or start-last_start>=11*10**9,'spacing')
        last_start,last=start,end
        elapsed=end-start
        if 'failure' in response:
            totals['calls']+=1
            totals['unmetered']+=1
            if response['failure']=='RATE_LIMIT':
                flag('HTTP_429_QUOTA_OR_RATE_UNKNOWN')
                hold='PROVIDER_RATE_LIMITED'
            else:
                flag('TIMEOUT','elapsed_ns',elapsed,seconds*10**9)
                if mode=='gemini':
                    hold='PAID_USAGE_UNKNOWN'
            return finish('DISCARD',usage=dict(ns=elapsed,unmetered=True))

        text,stats=parse(mode,response['raw'])
        if not continuing:
            check(elapsed<=seconds*10**9,'duration')
            check(stats['input']<=bound and stats['output']<=n,'meter exceeded')
        for k in ['input','output','thoughts','nusd']:
            totals[k]+=stats[k]
        totals['calls']+=1
        usage=dict(**stats,ns=elapsed)
        if not continuing:
            return text,usage

        # Count even unusable replies. A known capped response is different
        # from a complete response exactly on a limit or a missing receipt.
        reject=stats['truncated']
        if stats['truncated']:
            flag('PROVIDER_CUTOFF','output_tokens',stats['output'],n)
        if stats['input']>bound:
            flag('INPUT_ABOVE_ESTIMATE','input_bound',stats['input'],bound)
        for metric,actual,maximum in [('input_tokens',stats['input'],limit),
                                      ('output_tokens',stats['output'],n),
                                      ('elapsed_ns',elapsed,seconds*10**9)]:
            if actual>=maximum:
                flag('EXCEEDED' if actual>maximum else 'REACHED',metric,actual,maximum)
                reject |= actual>maximum
        if mode=='gemini' and totals['nusd']>=plan['cap_nusd']:
            spent=totals['nusd']
            flag('SPEND_EXCEEDED' if spent>plan['cap_nusd'] else 'SPEND_REACHED',
                 'total_nusd',spent,plan['cap_nusd'])
            hold='PAID_BUDGET_EXHAUSTED'
            reject |= spent>plan['cap_nusd']
        if flags:
            usage['breakdown']=breakdown(mode,response['raw'],stats,elapsed)
            return finish('DISCARD' if reject else 'CONTINUE','' if reject else text,usage)
        return text,usage

    results={}
    try:
        put('plan.json',plan)
        for name in plan['order']:
            answer,meter=dispatch(name,'diagnosis')
            ok=gate(obj['tasks'][name],answer)
            record=dict(passed=ok,reply=ledger.get(name+'.diagnosis.reply'),study=fingerprint)
            put(name+'.gate',record)
            intact()
            item=dict(passed=ok,diagnosis=answer,diagnosis_meter=meter)
            if ok:
                solution,usage=dispatch(name,'repair',answer)
                item.update(repair=solution,repair_meter=usage)
            results[name]=item
        detail={}
        if continuing:
            call_limit=2*len(plan['order'])
            detail=dict(job=plan['job'],policy=POLICY,events=events,
                        call_budget=dict(used=totals['calls'],limit=call_limit,
                                         reached=totals['calls']==call_limit),
                        status='FLAGGED' if events else 'COMPLETE',
                        cost_known=mode!='gemini' or totals['unmetered']==0)
        put('closed.json',dict(study=fingerprint,entries=ledger.copy(),totals=totals,**detail))
        intact()
        check(ledger==_inventory(root) and (not replay or ledger['closed.json']==closure))
        return dict(closure=ledger['closed.json'],study=fingerprint,totals=totals,**detail),results
    except Exception as exc:
        if not replay:
            stop=dict(completed=totals['calls'],reason=type(exc).__name__)
            if continuing:
                stop.update(events=events,known_usage=totals,
                            reservations=[key for key in ledger if key.endswith('.start')],
                            status='RECONCILE_BEFORE_ANY_NEW_CALL')
            write(root/'STOP.json',stop)
        raise

def collect(pack,mode,root,approval):
    return _run(pack,mode,root,approval=approval)[0]

def verify(pack,mode,root,closure):
    check(type(closure) is str and len(closure)==64)
    return _run(pack,mode,root,closure=closure)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['plan','collect','verify','export'])
    p.add_argument('pack',type=Path)
    p.add_argument('mode',choices=MODELS)
    p.add_argument('root',type=Path)
    p.add_argument('--approval')
    p.add_argument('--closure')
    p.add_argument('--output',type=Path)
    a=p.parse_args()
    args=(a.pack,a.mode,a.root)
    if a.action=='plan':
        output=dict(approval=permit(*args),plan=config(*args[:2])[1])
    elif a.action=='collect':
        output=collect(*args,a.approval)
    else:
        output=verify(*args,a.closure)[0]
        if a.action=='export':
            check(a.output and not a.output.exists())
            write(a.output,{k.name:k.read_text('utf-8') for k in a.root.iterdir()})
            output['file_sha256']=sha(a.output)
    print(json.dumps(output,sort_keys=True))

if __name__=='__main__':
    main()
