"""A row diagnosis and a tool-assisted diagnosis of identical period failures."""
import hashlib
import json

from . import diagnosis65, providers, trace66
from .engineering import digest, require

CONFIG=trace66.CONFIG.copy()
ORDER=['x-rows','x-tool','y-tool','y-rows']
PINS=trace66.PINS
FAULTS={'x':'i * len(block) + local',
        'y':'i * width + local - (1 if local == 0 else 0)'}
INPUTS={
    'x':([[1,-9,4,2,0,3,6,0,-8,0,1,0,2,7],4,7],[[1,-6,1,3,-7,2,9,0,1,0,-5],3,5]),
    'y':([[3,-7,2,1,0,-5,-8,1,0,6,2],3,6],[[0,0,-9,3,2,1,-8,1,2,0,0,0,7,4,2],6,7])}
OPTIONS=('A shifts a hit at the start of a period backwards one sample. '
         'B compares signed values only. C uses the short final period length as the stride. '
         'D discards a short final period.')
TOOL_SCHEMA=dict(type='object',required=['cause','rule'],additionalProperties=False,
                 properties=dict(cause=dict(type='string',enum=list('ABCD')),rule=dict(type='string')))
LABELS={'x':'C','y':'A'}


def helpers_for(sources):
    require({k:hashlib.sha256(v.encode()).hexdigest() for k,v in sources.items()}==PINS,
            'helper history differs')
    scope={'__builtins__':dict(abs=abs,len=len,enumerate=enumerate)}
    # Only the two exact previously reviewed helper sources may enter this scope.
    for name in PINS:
        exec(sources[name],scope)
    return scope


def broken(key):
    return trace66.broken('p').replace(trace66.FAULTS['p'],FAULTS[key])


def measure(key,helpers):
    scope=helpers_for(helpers)
    main,probe=INPUTS[key]
    bad=broken(key)
    exec(bad,scope)
    samples,width,limit=main
    observed=scope['clip_positions'](*main)
    rows=[]
    for i,group in enumerate(scope['periods'](samples,width)):
        hit=scope['first_clip'](group,limit)
        start=width*i
        required=next((k for k in range(start,min(start+width,len(samples))) if abs(samples[k])>=limit),-1)
        require(required==(-1 if hit<0 else start+hit),'unverified helper output')
        rows.append(dict(block=i,start=start,local=hit,observed=observed[i],required=required))
    require(any(r['observed']!=r['required'] for r in rows),'missing failure')
    return dict(main=main,probe=probe,broken=bad,trace=rows)


def make_plan(helpers):
    return dict(version='0.6.7',order=ORDER.copy(),profile=CONFIG.copy(),attempts=1,context=4096,
                max_calls=8,helpers=helpers,options=OPTIONS,
                cases={k:measure(k,helpers) for k in INPUTS})


def truth(key,case):
    first=next(r for r in case['trace'] if r['observed']!=r['required'])
    samples,width,limit=case['probe']
    start=(len(samples)-1)//width*width
    prediction=next(k for k in range(start,len(samples)) if abs(samples[k])>=limit)
    return dict(cause=LABELS[key],block=first['block'],local=first['local'],
                expected=first['required'],probe=prediction)


def payload(plan,lane,diagnosis=None):
    require(lane in ORDER,'wrong comparison lane')
    key,arm=lane.split('-')
    case=plan['cases'][key]
    common=('Find the first sample with abs(value) >= limit in each period. Return its absolute '
            'index in the recording or -1 for a clean period. All indices are zero-based. '
            'A period starts at its number times width. Keep the short final period.\n'
            'Verified helpers (read only):\n'+''.join(plan['helpers'][n] for n in PINS)
            +'Faulty code:\n'+case['broken']+'Main (samples,width,limit): '+json.dumps(case['main'])+'\n')
    if diagnosis is None:
        system='Diagnose the audio index calculation. Return only the requested JSON object.'
        text=(common+'Measured trace (observed is faulty, required is correct):\n'
              +trace66.render(case['trace'],'rows')+'\nSecond input (samples,width,limit): '
              +json.dumps(case['probe'])+'\nCauses: '+OPTIONS+'\n')
        if arm=='rows':
            text+=('Return cause (letter), block (first period with unequal observed and required), '
                   'local (first hit inside that period), expected (required absolute index there), '
                   'probe (absolute index of the FIRST hit in the FINAL period of the second input). '
                   'Compute the probe separately. Use integers for all four numbers.')
            schema=trace66.SCHEMA
        else:
            text+=('Return cause (letter) and rule (the corrected arithmetic expression for the absolute index '
                   'when local >= 0). A calculator applies your rule on both recordings to find the first error '
                   'and predict the first hit in the final period of the second input. Clean periods are handled. '
                   'Use only i (period number), width, size (length of this period), local (first hit inside it), '
                   '0, 1, +, -, *, parentheses. Degree at most two. At most 15 operands and binary operations '
                   'combined, 96 ASCII characters. Expression only, no assignment.')
            schema=TOOL_SCHEMA
    else:
        diagnosis65.validate(diagnosis65.PREFIX+json.dumps(diagnosis),digest(truth(key,case)))
        system='Return one JSON object mapping clip_positions.py to the complete corrected Python function.'
        text=(common+'Verified diagnosis: '+json.dumps(diagnosis,sort_keys=True)+'\n'+OPTIONS+
              '\nOnly repair clip_positions. Keep the signature. No imports, annotations, test code or helper definitions. '
              'Call periods exactly once even on empty input and first_clip exactly once for every period in order. '
              'Use both returned values. Preserve the inputs and return a list of integers.')
        schema=trace66.REPAIR
    return providers._chat_payload(CONFIG,system,text,schema)


def decide(plan,lane,raw):
    """Retain who computed the positions. A wrong rule never gets repaired by the judge."""
    from . import period_rule67 as calculator
    require(lane in ORDER and type(raw) is dict,'wrong submission')
    key,arm=lane.split('-')
    case=plan['cases'][key]
    result=dict(raw=raw,positions_by='model' if arm=='rows' else 'calculator')
    if arm=='tool':
        require(set(raw)=={'cause','rule'} and raw['cause'] in list('ABCD'),'wrong tool proposal')
        tape=calculator.parse(raw['rule'])
        helpers=helpers_for(plan['helpers'])
        positions=calculator.apply(tape,case['main'],case['probe'],
                                   [r['observed'] for r in case['trace']],
                                   helpers['periods'],helpers['first_clip'])
        result['equivalent']=calculator.consistent(tape)
        if positions is None:
            return dict(result,status='FAIL',wrong=['no_divergence'])
        answer=dict(cause=raw['cause'],**positions)
    else:
        answer=raw
    diagnosis65.parse(diagnosis65.PREFIX+json.dumps(answer,allow_nan=False))
    gold=truth(key,case)
    misses=sorted(k for k in gold if answer[k]!=gold[k])
    if result.get('equivalent') is False:
        misses.append('rule')
    if not misses:
        diagnosis65.validate(diagnosis65.PREFIX+json.dumps(answer),digest(gold))
    return dict(result,answer=answer,wrong=misses,status='FAIL' if misses else 'PASS')
