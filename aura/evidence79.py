"""Bounded investigation and a shared, typed expression builder."""
import ast
from itertools import combinations
import json

from . import hybrid73, providers, reconstruct78 as prior, repair72
from .engineering import digest, require
from .trace66 import CONFIG
from .selftest77 import recognized

FRESH=['pitch','elapsed','drain','decimate','rotate','tiles']
HISTORY=['lanes','stripe']
DOMAINS=FRESH+HISTORY
ARMS=['fixed','dynamic']
ORDER={d:ARMS[::(-1 if i%2 else 1)] for i,d in enumerate(DOMAINS)}
PARENT_ROLES={'lanes':'lanes_visible','stripe':'stripe_blind'}
NAMES=dict(pitch=['width','align','stride'],elapsed=['old','new','period','ticks'],
           drain=['fill','served','arrive','left'],decimate=['slot','phase','step','index'],
           rotate=['x','y','side','offset'],tiles=['length','chunk','tail'])
TOTALS=dict(pitch=6144,elapsed=8280,drain=12393,decimate=17920,rotate=25332,tiles=2511)
SEEDS=dict(pitch='stride == width // align * align',elapsed='ticks == (new - old) % period',
           drain='left == fill + arrive - served',decimate='index == slot * step',
           rotate='offset == x * side + y',tiles='tail == length % chunk')
CONTRACTS={
    'pitch':'The DMA scanline stride is the smallest multiple of align at least width. width 1..24, align 1..8, stride 1..32.',
    'elapsed':'A down-counter decrements every tick and wraps from zero to period minus one. Starting at old and ending at new, at most period minus one ticks elapsed. period 2..13, old, new and ticks 0..period-1.',
    'drain':'A FIFO initially contains fill items. Serve up to served of those available, then add arrive new items. No capacity limit. left is the final occupancy. fill, served, arrive 0..8, left 0..16.',
    'decimate':'Sample index phase is the first retained sample. Then keep every step samples. Number retained slots from zero. index is the source sample in slot. slot 0..7, step 2..8, phase 0..step-1, index 0..63.',
    'rotate':'Rotate a square grayscale image 90 degrees clockwise. One byte per pixel, origin top left, x right and y down. offset is the zero-based row-major destination byte address of original pixel (x,y). side 2..10, x,y 0..side-1, offset 0..side*side-1.',
    'tiles':'Split length items into consecutive blocks of size chunk. The final block may be shorter. tail is the length of the last nonempty block. length 1..31, chunk and tail 1..9.'}
for _d in HISTORY:
    for _dest,_src in [(NAMES,prior.NAMES),(TOTALS,prior.TOTALS),(SEEDS,prior.SEEDS),(CONTRACTS,prior.CONTRACTS)]:
        _dest[_d]=_src[_d]

# Predetermined before running any investigator. First row reproduces the fault.
INPUTS={
 'pitch':[[5,4,8],[8,4,8],[1,1,1],[6,3,9],[11,5,10],[14,4,16],[24,8,24],[22,7,28]],
 'elapsed':[[1,6,8,3],[4,4,9,0],[6,3,7,4],[0,3,4,1],[5,2,6,3],[7,4,9,3],[2,1,5,2],[1,7,10,4]],
 'drain':[[3,5,2,2],[4,2,1,3],[1,0,3,3],[0,2,6,6],[6,6,0,0],[8,1,8,15],[2,4,4,2],[6,2,3,8]],
 'decimate':[[2,1,3,7],[1,0,4,4],[3,2,5,15],[4,1,2,9],[0,5,7,5],[4,2,4,17],[2,0,6,12],[1,1,3,5]],
 'rotate':[[1,0,3,5],[1,1,3,4],[0,1,2,1],[2,3,4,8],[1,3,5,6],[0,0,8,7],[4,4,7,32],[6,5,8,50]],
 'tiles':[[8,4,4],[7,4,3],[13,5,5],[17,3,2],[1,6,1],[25,5,5],[11,2,2],[9,3,1]],
 'lanes':[[3,4,3],[4,5,4],[0,2,1],[1,4,0],[3,6,3],[6,7,5],[4,8,5],[7,8,7]],
 'stripe':[[1,3,0],[0,3,0],[2,3,1],[3,3,2],[6,3,0],[8,4,1],[4,5,2],[11,2,1]]}
PROBES=dict(pitch=[19,8,24],elapsed=[2,10,13,5],drain=[0,8,7,7],
            decimate=[7,6,8,62],rotate=[8,7,10,82],tiles=[27,9,9],
            lanes=[19,20,19],stripe=[17,7,1])
MEASURE=32
VISIBLE=8
SYSTEM='You are an engineer. Return one JSON object with a string field answer.'
FORMAT=prior.FORMAT
RULES=('Write one integer Python expression for the requested value, without assignment or comparison to the output. '
       'Use only the listed inputs, decimal digits 0, 1 and 2 as individual integer literals, parentheses, + - * // %, '
       'and conditional expressions with Boolean comparisons, and/or/not. No calls, imports, comments or floats. '
       'If unsure, answer ABSTAIN.')


def legal(d,args):
    if d not in NAMES or type(args) not in (tuple,list) or len(args)!=len(NAMES[d]) or not all(type(n) is int for n in args):
        return False
    if d=='pitch':
        w,a,s=args
        return 1<=w<=24 and 1<=a<=8 and 1<=s<=32
    if d=='elapsed':
        x,y,p,t=args
        return 2<=p<=13 and all(0<=v<p for v in (x,y,t))
    if d=='drain':
        f,s,a,n=args
        return all(0<=i<=8 for i in (f,s,a)) and 0<=n<=16
    if d=='decimate':
        k,p,s,i=args
        return 0<=k<=7 and 2<=s<=8 and 0<=p<s and 0<=i<64
    if d=='rotate':
        x,y,s,o=args
        return 2<=s<=10 and 0<=x<s and 0<=y<s and 0<=o<s*s
    if d=='tiles':
        n,b,t=args
        return 1<=n<=31 and 1<=b<=9 and 1<=t<=9
    if d=='lanes':
        i,n,k=args
        return 2<=n<=23 and 0<=i<n and 0<=k<n
    i,n,k=args
    return 0<=i<=95 and 2<=n<=8 and 0<=k<n


def validate(d,rows):
    require(type(rows) is list and all(type(r) is list and legal(d,r[:-2])
            and type(r[-1]) is type(r[-2]) is bool for r in rows),'invalid measurement')
    require(len(rows)==len({tuple(r[:-2]) for r in rows}),'repeated input')


def failed(r):
    return r[-1]!=r[-2]


def neighbors(d,initial):
    """Use only the first eight observations to propose new local experiments."""
    validate(d,initial)
    require([r[:-2] for r in initial]==INPUTS[d],'changed anchors')
    ordered=sorted(initial,key=lambda r:not failed(r))
    inputs=[list(x) for x in INPUTS[d]]
    # Each axis gets a turn, with failures first inside each round.
    for shift in (-1,1):
        for j in range(len(NAMES[d])):
            for row in ordered:
                x=row[:-2]
                x[j]+=shift
                if legal(d,x) and x not in inputs:
                    inputs.append(x)
                    if len(inputs)==MEASURE:
                        return inputs[VISIBLE:]
    raise ValueError('insufficient neighborhood')


def select(d,rows):
    """Pick three disjoint neighboring pairs. Prefer changes in correctness and label."""
    validate(d,rows)
    require(len(rows)==MEASURE and [r[:-2] for r in rows[VISIBLE:]]==neighbors(d,rows[:VISIBLE]),
            'wrong measurement sequence')
    require(failed(rows[0]) and not failed(rows[1]),'need a failure and a passing control')
    remaining=set(range(2,len(rows)))
    chosen=[0,1]
    used=set()
    for _ in range(3):
        choices=[]
        for i,j in combinations(sorted(remaining),2):
            a,b=rows[i],rows[j]
            axes=[k for k,(x,y) in enumerate(zip(a[:-2],b[:-2],strict=True)) if x!=y]
            if len(axes)!=1:continue
            axis=axes[0]
            distance=abs(a[axis]-b[axis])
            score=(distance!=1,failed(a)==failed(b),a[-1]==b[-1],axis in used,
                   not (failed(a) or failed(b)),distance,i,j,axis)
            choices.append(score)
        require(choices,'too few disjoint pairs')
        *_,i,j,axis=min(choices)
        chosen.extend([i,j])
        remaining.difference_update([i,j])
        used.add(axis)
    return dict(fixed=list(range(1,9)),dynamic=[i+1 for i in chosen])


def outputs(d,raw,rows):
    return hybrid73.run_rows(d,raw,rows,names=NAMES)


def measurements(d,rows,draft):
    indices=select(d,rows)
    require(outputs(d,draft,rows)==[r[-2] for r in rows],'old outputs changed')
    require(PROBES[d] not in [r[:-2] for r in rows],'reserved input overlap')
    return dict(domain=d,rows=rows,indices=indices)


def panel(d,rows):
    validate(d,rows)
    require(len(rows)==8 and [r[:-2] for r in rows[:2]]==INPUTS[d][:2],'wrong panel')
    missed=[i+1 for i,r in enumerate(rows) if failed(r)]
    require(0<len(missed)<8 and missed[0]==1 and {r[-1] for r in rows}=={False,True},'unbalanced panel')
    return dict(domain=d,contract=CONTRACTS[d],names=NAMES[d],rows=rows,failed=missed)


def packet(d,method,measured,draft):
    require(method in ARMS and digest(measurements(d,measured['rows'],draft))==digest(measured),'selection drift')
    return panel(d,[measured['rows'][i-1] for i in measured['indices'][method]])


def prompt(data):
    d=data['domain']
    require(digest(panel(d,data['rows']))==digest(data),'unexpected information')
    names=NAMES[d]
    lines=[CONTRACTS[d],'Measured ['+', '.join(names+['actual','required'])+'] for the broken equality test:',
           json.dumps(data['rows'],separators=(',',':')),
           'Compute '+names[-1]+' using only '+', '.join(names[:-1])+'. The test will compare your result to '+names[-1]+'.',
           RULES]
    return providers._chat_payload(CONFIG,SYSTEM,'\n'.join(lines),FORMAT)


def expression_type(node):
    def need(parts,kind):
        if any(expression_type(x) is not kind for x in parts):
            raise TypeError('invalid operand')
    if isinstance(node,ast.Name):return int
    if isinstance(node,ast.Constant):
        require(type(node.value) is int,'integer literals only')
        return int
    if isinstance(node,ast.BinOp):
        need([node.left,node.right],int)
        return int
    if isinstance(node,ast.UnaryOp):
        t=bool if isinstance(node.op,ast.Not) else int
        need([node.operand],t)
        return t
    if isinstance(node,ast.Compare):
        need([node.left]+node.comparators,int)
        return bool
    if isinstance(node,ast.BoolOp):
        need(node.values,bool)
        return bool
    if isinstance(node,ast.IfExp):
        need([node.test],bool)
        result=expression_type(node.body)
        need([node.orelse],result)
        return result
    raise ValueError('unsupported expression')


def build(d,answer):
    require(type(answer) is str and 0<len(answer)<=512,'wrong expression')
    node=hybrid73.tree(d,answer,names={d:NAMES[d][:-1]})
    for part in ast.walk(node):
        if isinstance(part,ast.Constant):
            require(ast.get_source_segment(answer,part) in ('0','1','2'),'wrong literal spelling')
    if expression_type(node) is not int:
        raise TypeError('expected an integer')
    raw=NAMES[d][-1]+' == ('+answer+')'
    predicate=hybrid73.tree(d,raw,names=NAMES)
    require(ast.dump(predicate.comparators[0])==ast.dump(node),'builder changed expression')
    return raw


def routine(d,raw):
    body=hybrid73.tree(d,raw,names=NAMES)
    return 'def test_value('+', '.join(NAMES[d])+'):\n    return '+ast.unparse(body)+'\n'


def grade(d,old,new,proof):
    return repair72.decision(d,old,new,proof,totals={d:(TOTALS[d],TOTALS[d]-MEASURE-1)})


def manifest(d,data,probe):
    from .investigation75 import record_job
    from . import feedback71
    qa=f"        self.assertEqual(json.dumps(r,sort_keys=True),{json.dumps(data,sort_keys=True)!r})\n"
    observed=record_job('observe',[],'Verify the public measurements for '+d+'.',qa)
    public=[(tuple(r[:-2]),r[-1]) for r in data['rows']]
    private=[(tuple(probe[:-2]),probe[-1])]
    # No worker receives the broken implementation through the baseline module.
    repair=dict(brief=CONTRACTS[d],instructions=RULES,needs=['observe'],files={d+'.py':routine(d,'False')},
                public={'test_public.py':feedback71.suite(d,public)},
                private={'test_probe.py':feedback71.suite(d,private)})
    joined=f"""import json,unittest
from observe import DATA
from {d} import test_value
class Joined(unittest.TestCase):
    def test_measured(self):
        r=json.loads(DATA)
        self.assertEqual(r['domain'],{d!r})
        self.assertEqual(r['rows'],{data['rows']!r})
        for row in r['rows']:
            self.assertIs(test_value(*row[:-2]),row[-1])
"""
    return dict(jobs=dict(observe=observed,repair=repair),final={'test_joined.py':joined})


reopen=prior.reopen


def classify(d,draft,raw,proof):
    seed,previous=proof['seed'],proof['draft']
    grade(d,SEEDS[d],raw,seed)
    grade(d,draft,raw,previous)
    for a,b in ((seed,previous),(seed['heldout'],previous['heldout'])):
        require((a['passed'],a['errors'])==(b['passed'],b['errors']),'disagreeing grades')
    if raw==draft:
        require(previous['gained']==previous['lost']==previous['errors']==0,'contradictory repeat')
        return 'NO_CHANGE'
    if previous['errors']:
        return 'INVALID_RESULT'
    if not (previous['gained'] or previous['lost']):
        return 'NO_PROGRESS'
    if seed['lost'] or previous['lost']:
        return 'REGRESSION'
    if previous['still_failed']:
        return 'INCOMPLETE'
    return 'PASS'
