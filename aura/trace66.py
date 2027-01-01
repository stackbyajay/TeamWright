"""Present the same measured PCM facts in either parallel arrays or aligned rows."""
import hashlib
import json

from . import diagnosis65, providers
from .engineering import digest, require

PINS = dict(first_clip='dd9f19f300bf9b258db5ee8e811d24f35c88cbb27f88bf2e23abb8b16f2979de',
            periods='f30e3093c36a390fe38e24a7632244ecb2aec75f968c861b85e1f2b4f9d33bf5')
ORDER = ['p-columns','p-rows','q-rows','q-columns']
CONFIG = dict(kind='ollama',model='qwen2.5-coder:7b',
              endpoint='http://127.0.0.1:11555/api/chat',max_tokens=512,timeout=300)
FAULTS = dict(p='i * (width - 1) + local',q='i * width + local + 1')
INPUTS = dict(p=([[1,-8,0,4,1,2,3,0,1,-7,9,0,-9,2],4,7], [[5,1,3,2,0,1,-3,2,-6],3,5]),
              q=([[1,2,0,4,3,0,2,-3,8,0,1,-9,4],5,8], [[0,-9,2,1,3,0,7,0,2,-7,3],4,7]))
OPTIONS = ('A compares signed values only. B counts the first sample inside a period as 1. '
           'C discards a short final period. D uses a stride shorter than the period width.')
FIELDS = ('block','start','local','observed','required')
SCHEMA = dict(type='object',required=['cause','block','local','expected','probe'],
              properties=dict(cause=dict(type='string',enum=list('ABCD')),
                              **{k:dict(type='integer') for k in ('block','local','expected','probe')}),
              additionalProperties=False)
REPAIR = dict(type='object',required=['clip_positions.py'],additionalProperties=False,
              properties={'clip_positions.py':dict(type='string')})

def broken(case):
    return ("def clip_positions(samples, width, limit):\n"
            "    out = []\n"
            "    for i, block in enumerate(periods(samples, width)):\n"
            "        local = first_clip(block, limit)\n"
            "        out.append(-1 if local < 0 else "+FAULTS[case]+")\n"
            "    return out\n")


def measure(case, helpers):
    """Only inspected helpers and the two built-in fault definitions run here."""
    require({k:hashlib.sha256(v.encode()).hexdigest() for k,v in helpers.items()}==PINS,
            'unverified helper')
    public, probe = INPUTS[case]
    source = broken(case)
    ns = {'__builtins__':dict(abs=abs,len=len,enumerate=enumerate)}
    for code in [*helpers.values(),source]:
        exec(code,ns)
    samples,width,limit = public
    bad = ns['clip_positions'](samples,width,limit)
    rows = []
    for i,period in enumerate(ns['periods'](samples,width)):
        local = ns['first_clip'](period,limit)
        pos = i*width
        want = next((j for j in range(pos,min(pos+width,len(samples))) if abs(samples[j])>=limit),-1)
        require(want == (-1 if local<0 else pos+local), 'helper disagrees')
        rows.append(dict(block=i,start=pos,local=local,observed=bad[i],required=want))
    require(sum(r['observed']!=r['required'] for r in rows)>=2,'need multiple failure rows')
    return dict(main=public,probe=probe,broken=source,trace=rows)


def make_plan(helpers):
    return dict(version='0.6.6',helpers=helpers,order=ORDER.copy(),profile=CONFIG.copy(),
                attempts=1,context=4096,max_calls=8,options=OPTIONS,
                cases={k:measure(k,helpers) for k in FAULTS})


def truth(key,case):
    r = next(r for r in case['trace'] if r['required']!=r['observed'])
    samples,width,threshold = case['probe']
    start = ((len(samples)-1)//width)*width
    hit = next(j for j in range(start,len(samples)) if abs(samples[j])>=threshold)
    return dict(cause={'p':'D','q':'B'}[key],block=r['block'],local=r['local'],
                expected=r['required'],probe=hit)


def render(rows,style):
    require(style in ('columns','rows'), 'unexpected trace style')
    data = ([{k:r[k] for k in FIELDS} for r in rows] if style=='rows' else
            {k:[r[k] for r in rows] for k in FIELDS})
    return json.dumps(data,separators=(',',':'))


def payload(plan,lane,diagnosis=None):
    require(lane in ORDER, 'unknown lane')
    key,style=lane.split('-')
    problem=plan['cases'][key]
    context=('In each period, find the first sample with abs(value) >= limit. Return its absolute '
             'index in the recording or -1 for a clean period. All indices are zero-based. '
             'A period starts at its number times width. Keep the short final period.\n'
             'Verified helpers (read only):\n'+''.join(plan['helpers'][n] for n in PINS)
             +'Faulty code:\n'+problem['broken']+'Main (samples,width,limit): '+json.dumps(problem['main'])+'\n')
    if diagnosis is None:
        system='Diagnose the audio index calculation. Return only the requested JSON object.'
        text=(context+'Measured trace (observed is faulty, required is correct):\n'+render(problem['trace'],style)
              +'\nSecond input (samples,width,limit): '+json.dumps(problem['probe'])
              +'\nCauses: '+OPTIONS+'\nReturn cause (letter), block (first period with unequal observed and required), '
              'local (first hit inside that period), expected (required absolute index there), '
              'probe (absolute index of the FIRST hit in the FINAL period of the second input). '
              'Compute the probe separately. Use integers for all four numbers.')
        schema=SCHEMA
    else:
        diagnosis65.validate(diagnosis65.PREFIX+json.dumps(diagnosis),digest(truth(key,problem)))
        system='Return one JSON object mapping clip_positions.py to the complete corrected Python function.'
        text=(context+'Verified diagnosis: '+json.dumps(diagnosis,sort_keys=True)+'\n'+OPTIONS+
              '\nOnly repair clip_positions. Keep the signature. No imports, annotations, test code or helper definitions. '
              'Call periods exactly once even on empty input and first_clip exactly once for every period in order. '
              'Use both returned values. Preserve the inputs and return a list of integers.')
        schema=REPAIR
    return providers._chat_payload(CONFIG,system,text,schema)


def grade(key,case,answer):
    text=diagnosis65.PREFIX+json.dumps(answer,allow_nan=False)
    diagnosis65.parse(text)
    gold=truth(key,case)
    misses=sorted(k for k,v in gold.items() if answer[k]!=v)
    if not misses:
        diagnosis65.validate(text,digest(gold))
    return dict(status='FAIL' if misses else 'PASS',wrong=misses,answer=answer)
