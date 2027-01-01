"""Paired inquiry. Choose inputs from predictions before asking for labels."""
import ast
import json
from itertools import product,combinations
from . import hybrid73 as h,repair72,feedback71,providers,tools70
from .engineering import require,digest
from .trace66 import CONFIG

NAMES=dict(tail=['length','block','tail'],unpack=['code','span','value'],
           grant=['used','need','depth'],scan=['step','width','pos'])
TOTALS=dict(tail=9984,unpack=8640,grant=7176,scan=9200)
CONTRACTS={
'tail':'Split a stream of length bytes into consecutive chunks of block bytes, except that the last may be short. Return True iff tail is the number of valid bytes in the final nonempty chunk. An exact multiple ends with a full block. length 1..64, block 1..12, tail 0..12.',
'unpack':'Return True iff value is the signed reading of code modulo span. The signed range starts at negative half of span inclusive and ends at positive half exclusive. span is even, 4..32. code is 0..span-1 and value is -16..15.',
'grant':'A ring of depth slots has used entries. Return True iff adding need entries will leave at least one free slot. depth 2..24, used 0..depth-1, need 1..24.',
'scan':'A scanner moves one position per step from zero to width-1 and back. It never repeats an endpoint. Return True iff pos is its position at step, starting at step zero. width 2..24, step 0..2*width-3, pos 0..width-1.'}
SEEDS=dict(tail='tail == length % block',unpack='value == (code if code <= span // 2 else code - span)',
           grant='used + need <= depth',scan='pos == (step if step < width else 2 * width - 1 - step)')
INPUTS={
'tail':[[12,4,0],[16,8,8],[5,3,2],[7,5,4],[10,4,2],[2,5,0],[21,7,7]],
'unpack':[[4,8,4],[5,10,-5],[3,8,3],[7,8,-1],[1,6,-1],[6,10,0],[8,16,8]],
'grant':[[3,5,8],[0,6,6],[1,2,9],[3,7,8],[0,1,8],[4,1,9],[6,4,10]],
'scan':[[5,5,3],[6,5,3],[1,4,1],[2,3,2],[0,6,3],[3,5,4],[7,6,3]]}
OPTIONS={
'tail':['It reports the number of chunks.','It treats block as the stream length.',
        'It uses the remainder even when the last chunk is full.','It always reports a full chunk.'],
'unpack':['The midpoint code is incorrectly treated as positive.','The code subtracts twice the span.',
          'Every code is interpreted as negative.','Only zero is accepted.'],
'grant':['The check ignores used entries.','The check always reserves two slots.',
         'The check subtracts the request.','The check allows filling the last free slot.'],
'scan':['The scan starts at one.','The returning leg repeats the high endpoint.',
        'The outbound leg steps by two.','The scanner never changes direction.']}
CAUSE=dict(tail='C',unpack='A',grant='D',scan='B')
ORDER={d:(['fixed','active'] if i%2==0 else ['active','fixed']) for i,d in enumerate(NAMES)}
ARMS=dict(tail=['ai','det','hybrid'],unpack=['hybrid','ai','det'],grant=['det','hybrid','ai'],scan=['ai','hybrid','det'])


def space(d):
    if d=='tail':
        yield from product(range(1,65),range(1,13),range(13))
    elif d=='unpack':
        for m in range(4,33,2):
            yield from product(range(m),[m],range(-16,16))
    elif d=='grant':
        for n in range(2,25):
            yield from product(range(n),range(1,25),[n])
    else:
        require(d=='scan','unknown task')
        for w in range(2,25):
            yield from product(range(2*w-2),[w],range(w))


def tree(d,source):
    return h.tree(d,source,names=NAMES)


def outputs(d,source,rows):
    return h.run_rows(d,source,rows,names=NAMES)


def generate(d,public):
    return h.generate(d,public,names=NAMES,seeds=SEEDS)


def rescore(d,menu,rows):
    require(menu['domain']==d and menu['examples']==digest(rows[:6]),'different examples')
    def score(item):
        got=outputs(d,item['source'],rows)
        return dict(item,passed=sum(v is r[-1] for v,r in zip(got,rows)),
                    lost=sum(v is not r[-1] and r[-1] is r[-2] for v,r in zip(got,rows)))
    choices={key:score(x) for key,x in menu['choices'].items()}
    def rank(key):
        x=choices[key]
        return (-x['passed'],x['lost'],x['depth'],x['nodes'],len(x['source']),x['source'])
    return dict(menu,choices=choices,examples=digest(rows),deterministic=min(choices,key=rank))


def investigate(d,policy,menu,public,measure):
    """Collapse identical prediction vectors. Split leaders, then all choices."""
    require(policy in ('active','fixed') and [x[:-2] for x in public]==INPUTS[d][:6],'wrong panel')
    reserved={tuple(x) for x in INPUTS[d]}
    grid=sorted((x for x in space(d) if x not in reserved),key=lambda x:digest([d,list(x)]))
    blanks=[[*x,None,None] for x in grid]
    matrix={key:tuple(outputs(d,item['source'],blanks)) for key,item in menu['choices'].items()}
    rows=list(public)
    used=set()
    steps=[]
    for _ in range(2):
        ranked=rescore(d,menu,rows)
        scores={key:x['passed'] for key,x in ranked['choices'].items()}
        leaders=[k for k in scores if scores[k]==max(scores.values())]
        groups=[list(dict.fromkeys(matrix[k] for k in keys)) for keys in (leaders,scores)]
        pairs=[list(combinations(g,2)) for g in groups]
        def split(i):
            return tuple(sum(a[i] is not b[i] for a,b in p) for p in pairs)
        remaining=[i for i in range(len(grid)) if i not in used]
        idx=remaining[0] if policy=='fixed' else max(remaining,key=split)
        used.add(idx)
        x=list(grid[idx])
        before=dict(input=x,score=list(split(idx)),leaders=leaders,
                    predictions={key:col[idx] for key,col in matrix.items()})
        row=measure(x)
        require(digest(row[:-2])==digest(x) and type(row[-1]) is bool
                and type(row[-2]) is bool and outputs(d,SEEDS[d],[row])[0] is row[-2],'wrong observation')
        steps.append(dict(before,row=row))
        rows.append(row)
    return dict(policy=policy,steps=steps,pool=rescore(d,menu,rows))


def verified(d,answer,probe):
    return (type(answer) is dict and set(answer)=={'cause','expected'} and answer['cause']==CAUSE[d]
            and type(answer['expected']) is bool and answer['expected'] is probe[-1])


def base_text(domain,public):
    return (CONTRACTS[domain]+'\nCurrent expression: '+SEEDS[domain]+
            '\nMeasured ['+', '.join(NAMES[domain]+['current','required'])+']:\n'+
            json.dumps(public,separators=(',',':')))


def request(domain,stage,public,*,prior=None,answer=None,pool=None):
    require(len(public)==(6 if stage=='initial' else 8),'wrong public size')
    system='You are a Python engineer. Reply only with the requested JSON object.'
    text=base_text(domain,public)
    if stage in ('initial','diagnosis'):
        require(answer is None and pool is None,'no repair information during diagnosis')
        if stage=='diagnosis':
            require(type(prior) is dict and set(prior)=={'cause','expected'},'missing prior answer')
            text+=('\nYour provisional answer was '+json.dumps(prior,separators=(',',':'))+
                   '. The last two rows are new measurements. Reconsider both fields. Keep or change each based on evidence.')
        else:
            require(prior is None,'initial answer already present')
        options='\n'.join(k+'. '+v for k,v in zip('ABCD',OPTIONS[domain]))
        text+=('\nChoose the defect that explains the measurements.\n'+options+
               '\nFor the new input '+str(INPUTS[domain][-1])+' in the same parameter order, predict '
               'the REQUIRED Boolean result under the contract. Return cause (letter) and expected (boolean).')
        schema=h.DIAG_SCHEMA
    else:
        require(stage in ('ai','hybrid') and answer['cause']==CAUSE[domain],'wrong diagnosis')
        text+='\nConfirmed defect: '+OPTIONS[domain]['ABCD'.index(answer['cause'])]
        if stage=='ai':
            require(pool is None,'candidate leakage')
            text+='\nRepair every case while preserving correct results. '+repair72.RULES
            schema=feedback71.SCHEMA
        else:
            require(pool['domain']==domain and pool['examples']==digest(public),'wrong pool')
            choices=pool['choices']
            text+='\nChoose one proposed expression that implements the complete contract, including unseen cases. The scores are only for the eight measurements.\n'
            text+='\n'.join(f"{key} ({x['passed']}/8) {x['source']}" for key,x in choices.items())
            text+='\nReturn choice as one letter.'
            schema=dict(type='object',required=['choice'],additionalProperties=False,
                        properties=dict(choice=dict(type='string',enum=list(choices))))
    return providers._chat_payload(CONFIG,system,text,schema)


def selected(domain,arm,reply,pool):
    if arm=='ai':
        require(pool is None and type(reply) is dict and set(reply)=={'expression'},'expression only')
        raw=reply['expression']
        tree(domain,raw)
        return raw,None
    require(arm in ('det','hybrid') and pool['domain']==domain,'wrong candidate set')
    if arm=='hybrid':
        require(type(reply) is dict and set(reply)=={'choice'} and type(reply['choice']) is str
                and reply['choice'] in pool['choices'],'invalid selection')
        choice=reply['choice']
    else:
        require(reply is None,'model-free arm')
        choice=pool['deterministic']
    return pool['choices'][choice]['source'],choice


def decision(domain,new,report,exposed):
    require(9<=len(exposed)<=11 and len(set(map(tuple,exposed)))==len(exposed),'wrong held-out partition')
    return repair72.decision(domain,SEEDS[domain],new,report,totals={domain:(TOTALS[domain],TOTALS[domain]-len(exposed))})


def routine(domain,raw):
    return 'def test_value('+', '.join(NAMES[domain])+'):\n    return '+ast.unparse(tree(domain,raw))+'\n'


def manifest(domain,public,probe):
    cases=[(tuple(row[:-2]),row[-1]) for row in public]
    challenge=[(tuple(probe[:-2]),probe[-1])]
    job=dict(brief=CONTRACTS[domain],instructions=repair72.RULES,files={domain+'.py':routine(domain,SEEDS[domain])},
             needs=[],public={'test_public.py':feedback71.suite(domain,cases)},
             private={'test_extra.py':feedback71.suite(domain,challenge)})
    return dict(jobs={domain:job},final={'test_final.py':feedback71.suite(domain,cases+challenge)})
