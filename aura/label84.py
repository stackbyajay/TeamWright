"""Local one-bit printer investigation. The probe selector never sees a repair."""
from itertools import product
from pathlib import Path
from collections import Counter
import json

from .engineering import digest,require
from . import providers
from .wav_worker81 import PROFILE

ROOT=Path(__file__).resolve().parents[1]/'examples/label84'
NAMES=dict(a='ink_bits',b='pack_byte',d='encode_rows')
START={n+'.py':(ROOT/'base'/(n+'.py')).read_text() for n in NAMES.values()}
OPTIONS=dict(threshold=['strict','inclusive','reversed'],packing=['msb','lsb','right'],
             rows=['separate','continuous','drop'])
MACHINES=tuple(product(*OPTIONS.values()))
# Consistent input contracts for the two approaches. No masked quiz inputs here.
PROBES={
    'gray':('a',[[127,128,129],128]),
    'white':('a',[[255],255]),
    'full':('b',[[1,0,0,0,1,1,0,0]]),
    'short':('b',[[0,1,1,0,0]]),
    'pair':('d',[[[0,255,0],[255,0,0]],128]),
    'edge':('d',[[[128,127],[128,255]],128]),
    'aligned':('d',[[[0,255]*4,[255,0]*4],128])
}
QUIZ=dict(ink=('a',[[64,63],64]),byte=('b',[[1,0,0]]),data=('d',[[[0],[0]],128]))
RULES='''Repair a monochrome label encoder. Input rows are rectangular lists of integers 0..255. Empty image and empty rows allowed. Cutoff is an integer 0..256.
ink_bits(row, cutoff) returns a list of exact integers, 1 for x < cutoff else 0.
pack_byte(bits) receives 0..8 bits. Return one integer with first bit at bit 7 and zeros in unused low bits. Empty gives 0.
encode_rows(rows, cutoff) returns a flat list of integers, one byte per group. Call the supplied ink_bits once per row, then pack_byte once per nonempty group of up to eight bits. Call ink_bits even for empty rows. Start each row on a byte boundary. Pass each group as a list, including the final short group without adding bits.
Use plain lists and integers. Preserve all caller inputs.'''
DIAG='''Identify the three ORIGINAL behaviors. threshold strict means <, inclusive means <=, reversed means >=. packing msb means first bit at bit 7, lsb at bit 0, right means MSB first aligned to the right. rows separate starts every row afresh, continuous combines all rows before grouping, drop omits incomplete groups per row.
Predict the original faulty outputs, using ORIGINAL helpers. ink = ink_bits([64,63],64), byte = pack_byte([1,0,0]), data = encode_rows([[0],[0]],128). Return the three labels and three predicted outputs as JSON.'''
def compact(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)

def predict(name,role,args):
    cut,order,rows=name
    def ink(row,c):
        return [int({'strict':x<c,'inclusive':x<=c,'reversed':x>=c}[cut]) for x in row]
    def pack(bits):
        return sum(x << {'msb':7-i,'lsb':i,'right':len(bits)-1-i}[order] for i,x in enumerate(bits))
    if role=='a':return ink(*args)
    if role=='b':return pack(*args)
    require(role=='d','invalid role')
    img,c=args
    streams=[ink(r,c) for r in img]
    if rows=='continuous':streams=[sum(streams,[])]
    return [pack(bits[i:i+8]) for bits in streams for i in range(0,len(bits),8)
            if rows!='drop' or i+8<=len(bits)]

def choose(names,available):
    require(all(n in MACHINES for n in names) and len(set(names))==len(names),'invalid hypothesis set')
    require(len(set(available))==len(available) and set(available)<=PROBES.keys(),'invalid probe set')
    if len(names)<2 or not available:return None
    def size(p):
        return max(Counter(compact(predict(n,*PROBES[p])) for n in names).values())
    worst,key=min((size(k),k) for k in available)
    return key if worst<len(names) else None

def explain(n):
    return dict(zip(OPTIONS,n),**{k:predict(n,*test) for k,test in QUIZ.items()})

def investigate(observe):
    names=list(MACHINES)
    remaining=list(PROBES)
    trace=[]
    while len(names)>1:
        k=choose(names,remaining)
        if k is None:break
        remaining.remove(k)
        value=observe(k)
        role=PROBES[k][0]
        valid=(type(value) is int and 0<=value<=255 if role=='b' else
               type(value) is list and all(type(v) is int and 0<=v<=(1 if role=='a' else 255) for v in value))
        names=[n for n in names if valid and digest(predict(n,*PROBES[k]))==digest(value)]
        trace.append(dict(key=k,observed=value,survivors=len(names)))
    return dict(status='UNIQUE' if len(names)==1 else 'AMBIGUOUS' if names else 'UNKNOWN',
                matches=[list(n) for n in names],answer=explain(names[0]) if len(names)==1 else None,trace=trace)

def measure():
    # Trusted immutable starter only. Keep generated Python out of the coordinator.
    env={}
    for src in START.values():exec(src,env)
    def read(k):
        role,args=PROBES[k]
        return env[NAMES[role]](*args)
    report=investigate(read)
    require(report['status']=='UNIQUE','ambiguous or unsupported starter')
    return report

def facts(report):
    return [dict(fn=NAMES[PROBES[t['key']][0]],args=PROBES[t['key']][1],observed=t['observed'],
                 required=predict(('strict','msb','separate'),*PROBES[t['key']])) for t in report['trace']]

def files(role):
    return list(START) if role=='whole' else [NAMES[role]+'.py']

def schema(role):
    if role=='diagnosis':
        num=dict(type='integer',minimum=0,maximum=255)
        seq=dict(type='array',items=num,maxItems=4)
        props={k:dict(type='string',enum=v) for k,v in OPTIONS.items()}
        props.update(ink=seq,byte=num,data=seq)
    else:props={k:dict(type='string') for k in files(role)}
    return dict(type='object',properties=props,required=list(props),additionalProperties=False)

def request(role,public,dependencies,prior=None):
    code=role!='diagnosis'
    text=RULES+'\nOriginal files:\n'+'\n'.join(START.values())+'\nMeasured public cases:\n'+compact(public)
    if not code:
        require(not dependencies,'premature handoff')
        system='Diagnose the original Python code. Return JSON only.'
        text+='\n'+DIAG
    else:
        require(set(dependencies)==({'diagnosis','a','b'} if role=='d' else {'diagnosis'}),'incomplete handoff')
        system='Return only a JSON map of filenames to Python source. One plain function per file, same signature. No imports or Markdown. Helpers are provided in globals.'
        text+='\nVerified diagnosis of old behavior and old outputs: '+compact(dependencies['diagnosis'])
        if role=='d':
            text+='\nVerified helpers, already in scope:\n'+'\n'.join(dependencies[k][NAMES[k]+'.py'] for k in 'ab')
        text+='\nReplace '+', '.join(files(role))+' only. Implement the required behavior.'
    if prior is not None:
        require(prior['errors'],'unearned correction')
        text+='\nYour rejected submission: '+compact(prior['answer'])+'\nPublic mismatches: '+compact(prior['errors'])+'\nReturn one complete correction. Preserve passing cases.'
    return providers._chat_payload(PROFILE,system,text,schema(role))

PUBLIC_KEYS=('gray','short','edge')
EXPECTED=('strict','msb','separate')

def public_panel():
    env={}
    for source in START.values():exec(source,env)
    entries=[]
    for key in PUBLIC_KEYS:
        role,args=PROBES[key]
        entries.append(dict(fn=NAMES[role],args=args,observed=env[NAMES[role]](*args),
                            required=predict(EXPECTED,role,args)))
    return entries

def public_diagnosis(obj,public):
    require(type(obj) is dict and set(obj)==set(QUIZ)|set(OPTIONS),'diagnosis shape')
    name=tuple(obj[k] for k in OPTIONS)
    require(name in MACHINES,'invalid mechanism')
    require(all(type(obj[k]) is list and len(obj[k])<=4 and
                all(type(n) is int and 0<=n<=255 for n in obj[k]) for k in ('ink','data'))
            and type(obj['byte']) is int and 0<=obj['byte']<=255,'invalid prediction')
    errors=[]
    for k,row in zip(PUBLIC_KEYS,public,strict=True):
        pred=predict(name,*PROBES[k])
        if compact(pred)!=compact(row['observed']):
            errors.append(dict(fn=row['fn'],predicted_by_labels=pred,measured=row['observed']))
    mismatch=[k for k in QUIZ if compact(obj[k])!=compact(predict(name,*QUIZ[k]))]
    if mismatch:errors.append(dict(check_against_your_labels=mismatch))
    return errors

def artifact(role,obj):
    if role=='diagnosis':
        require(not public_diagnosis(obj,public_panel()),'unverified public diagnosis')
        return {'finding.py':'FINDING = '+compact(obj)+'\n'}
    require(type(obj) is dict and set(obj)==set(files(role))
            and all(type(s) is str and 0<len(s.encode())<8192 for s in obj.values()),'source inventory')
    return obj

# Queue tests isolate each worker. The integrated suite always binds real helpers.
def suite(role,private=False):
    if role=='diagnosis':
        ref=measure()['answer']
        idx=list(OPTIONS) if not private else list(QUIZ)
        checks=['import finding as f']+[f'self.assertEqual(f.FINDING.get({k!r}),{ref[k]!r})' for k in idx]
    else:
        keys=['full','pair','aligned','white'] if private else list(PUBLIC_KEYS)
        rows=[PROBES[k] for k in keys]
        if private:
            rows.extend([('a',[[254,255],256]),('b',[[]]),('d',[[[],[]],17])])
        targets='abd' if role=='whole' else role
        checks=[f'import {NAMES[k]} as {k}' for k in targets]
        if role=='d':
            checks.extend(['d.ink_bits = lambda xs,c: [int(x<c) for x in xs]',
                           'd.pack_byte = lambda xs: sum(x << (7-i) for i,x in enumerate(xs))'])
        if role=='whole':
            checks.extend(['d.ink_bits = a.ink_bits','d.pack_byte = b.pack_byte'])
        for k,args in rows:
            if k in targets:
                wanted=predict(EXPECTED,k,args)
                checks.append(f'self.assertEqual({k}.{NAMES[k]}(*{args!r}),{wanted!r})')
    return 'import unittest\nclass Project(unittest.TestCase):\n    def test_outputs(self):\n        '+'\n        '.join(checks)+'\n'

def mission(arm):
    require(arm in ('solo','hybrid'),'unknown workflow')
    jobs={}
    for k in (['diagnosis','whole'] if arm=='solo' else ['diagnosis','a','b','d']):
        seeds={'finding.py':'FINDING = {}\n'} if k=='diagnosis' else {n:START[n] for n in files(k)}
        needs=[] if k=='diagnosis' else ['diagnosis','a','b'] if k=='d' else ['diagnosis']
        jobs[k]=dict(files=seeds,needs=needs,brief=RULES,instructions=DIAG if k=='diagnosis' else 'Preserve the public interfaces.',
                     public={f'test_{k}.py':suite(k)},private={f'test_{k}.py':suite(k,True)})
    return dict(goal='Repair the one-bit label encoder',jobs=jobs,
                final={'test_integrated.py':suite('whole',True)})
