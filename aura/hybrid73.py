"""Diagnose a broken predicate, enumerate bounded edits and choose one repair."""
import ast
from itertools import combinations
import json
from . import editor72, repair72, feedback71, providers, tools70
from .engineering import require,digest
from .trace66 import CONFIG

NAMES=dict(overlap=['a0','a1','b0','b1'],sequence=['old','new','modulus'],
           raster=['row','col','columns','index'],mixer=['left','right','mixed'])
CONTRACTS={
 'overlap':'Two integer reservations are active from their start inclusive to their end exclusive. Return True iff they share active time. Touching alone does not count. 0 <= a0 < a1 <= 20 and 0 <= b0 < b1 <= 20.',
 'sequence':'old and new are positions in 0..modulus-1 on a forward counter, modulus 3..64. Return True iff moving forward from old to new with wrap takes a positive number of steps strictly less than half the modulus. Equal positions and exactly half a turn are invalid. The modulus may be odd.',
 'raster':'A packed image contains one byte per pixel and no padding. Rows and columns start at zero. Return True iff index is the byte offset of (row,col) in row-major order. Row 0..11, columns 1..16, col 0..columns-1, index 0..191.',
 'mixer':'Return True iff mixed equals the arithmetic mean of left and right, truncated toward zero. For integer samples, drop any fractional part toward zero even when negative. All three samples are in -16..15.'}
SEEDS={'overlap':'a0 <= b1 and b0 <= a1','sequence':'0 < (new - old) % modulus <= modulus // 2',
       'raster':'index == col * columns + row','mixer':'mixed == (left + right) // 2'}
# Public measurements, followed by a single unlabeled diagnosis probe.
INPUTS={
 'overlap':[[0,4,4,8],[7,10,2,7],[2,9,3,7],[3,5,1,2],[9,14,11,18],[5,7,5,7],[2,6,6,9]],
 'sequence':[[0,4,8],[6,2,8],[2,2,9],[7,1,8],[1,7,8],[3,5,7],[1,6,10]],
 'raster':[[1,3,8,11],[1,3,8,25],[0,2,6,2],[3,3,5,18],[2,1,9,12],[0,0,4,0],[1,0,5,5]],
 'mixer':[[-2,1,0],[-2,1,-1],[2,3,2],[-5,1,-2],[-3,-4,-3],[2,-2,1],[-1,0,0]]}
OPTIONS={
 'overlap':['The code rejects identical reservations.','The endpoint comparisons count contact as overlap.',
            'The code rejects all containment.','The two conditions are joined by OR.'],
 'sequence':['Wrapping across zero is always rejected.','Zero distance is allowed.',
             'A jump of exactly half the modulus is allowed.','The subtraction runs backwards.'],
 'raster':['The multiply and add use swapped coordinates.','Offsets begin at one.',
           'Every pixel is treated as two bytes.','Each row includes padding.'],
 'mixer':['It sums without scaling.','All positive fractions are rounded up.',
          'It subtracts the channels.','Floor division rounds a negative fraction away from zero.']}
CAUSE={'overlap':'B','sequence':'C','raster':'A','mixer':'D'}
TOTALS={k:(n,n-7) for k,n in zip(NAMES,(44100,89435,313344,32768))}
LIMIT=2048
SHORTLIST=5
ARMS={'overlap':['ai','det','hybrid'],'sequence':['hybrid','ai','det'],
      'raster':['det','hybrid','ai'],'mixer':['ai','hybrid','det']}
DIAG_SCHEMA=dict(type='object',required=['cause','expected'],additionalProperties=False,
                 properties=dict(cause=dict(type='string',enum=list('ABCD')),expected=dict(type='boolean')))


def tree(domain,source,*,names=NAMES):
    node=repair72.tree(domain,source,names=names)
    require(sum(1 for _ in ast.walk(node))<=127,"expression too large")
    return node


def run_rows(domain,source,rows,*,names=NAMES):
    code=compile(ast.Expression(tree(domain,source,names=names)),'<bounded expression>','eval')
    outputs=[]
    for row in rows:
        try:
            got=eval(code,{'__builtins__':{}},dict(zip(names[domain],row[:-2],strict=True)))
            outputs.append(got if type(got) is bool else None)
        except ArithmeticError:
            outputs.append(None)
    return outputs


def confirm(domain,public,probe):
    old=SEEDS[domain]
    require(len(public)==6 and [row[:-2] for row in public+[probe]]==INPUTS[domain],'wrong inputs')
    rows=public+[probe]
    require(all(x is y[-2] and type(x) is bool and type(y[-1]) is bool
                for x,y in zip(run_rows(domain,old,rows),rows)),'invalid measurement')
    require({x[-1]==x[-2] for x in public}=={True,False} and probe[-1]!=probe[-2],'no contrast')


def verified(domain,answer,probe):
    return (type(answer) is dict and set(answer)=={'cause','expected'} and answer['cause']==CAUSE[domain]
            and type(answer['expected']) is bool and answer['expected'] is probe[-1])


def base_text(domain,public):
    return (CONTRACTS[domain]+'\nCurrent expression: '+SEEDS[domain]+
            '\nMeasured ['+', '.join(NAMES[domain]+['current','required'])+']:\n'+
            json.dumps(public,separators=(',',':')))


def request(domain,stage,public,*,answer=None,pool=None):
    system='You are a Python engineer. Reply only with the requested JSON object.'
    text=base_text(domain,public)
    if stage=='diagnosis':
        require(answer is None and pool is None,'no repair information during diagnosis')
        options='\n'.join(k+'. '+v for k,v in zip('ABCD',OPTIONS[domain]))
        text+=('\nChoose the defect that explains the measurements.\n'+options+
               '\nFor the new input '+str(INPUTS[domain][-1])+' in the same parameter order, predict '
               'the REQUIRED Boolean result under the contract. Return cause (letter) and expected (boolean).')
        schema=DIAG_SCHEMA
    else:
        require(stage in ('ai','hybrid') and answer['cause']==CAUSE[domain],'wrong diagnosis')
        text+='\nConfirmed defect: '+OPTIONS[domain]['ABCD'.index(answer['cause'])]
        if stage=='ai':
            require(pool is None,'candidate leakage')
            text+='\nRepair every case while preserving correct results. '+repair72.RULES
            schema=feedback71.SCHEMA
        else:
            choices=pool['choices']
            text+='\nChoose one proposed expression that implements the complete contract, including unseen cases. The scores are only for the six measurements.\n'
            text+='\n'.join(f"{key} ({x['passed']}/6) {x['source']}" for key,x in choices.items())
            text+='\nReturn choice as one letter.'
            schema=dict(type='object',required=['choice'],additionalProperties=False,
                        properties=dict(choice=dict(type='string',enum=list(choices))))
    return providers._chat_payload(CONFIG,system,text,schema)


def basic(domain,source,*,names=NAMES):
    root=tree(domain,source,names=names)
    # Symmetric renames and a matched comparison change are single structural operations.
    for a,b in combinations(names[domain],2):
        yield tools70.substitute(root,{n:b if n==a else a if n==b else n for n in names[domain]})
    for op in editor72.FAMILIES[1]:
        if sum(type(node)==op for node in ast.walk(root))>1:
            for replacement in editor72.FAMILIES[1]:
                if replacement!=op:
                    class Change(ast.NodeTransformer):
                        def generic_visit(self,node):
                            return replacement() if type(node)==op else super().generic_visit(node)
                    yield ast.unparse(Change().visit(tree(domain,source,names=names)))
    # Standard integer division alternatives. No floats and no division calls.
    for pos,node in enumerate(ast.walk(root)):
        if isinstance(node,ast.BinOp) and type(node.op)==ast.FloorDiv:
            num,den=ast.unparse(node.left),ast.unparse(node.right)
            for value in (f'-(-({num}) // ({den}))',
                          f'({num}) // ({den}) if ({num}) >= 0 else -(-({num}) // ({den}))'):
                copy=tree(domain,source,names=names)
                target=list(ast.walk(copy))[pos]
                class ChangeDivision(ast.NodeTransformer):
                    def visit_BinOp(self,part):
                        return ast.parse(value,mode='eval').body if part is target else self.generic_visit(part)
                yield ast.unparse(ChangeDivision().visit(copy))
    yield from editor72.proposals(domain,source,names=names)


def generate(domain,public,*,names=NAMES,seeds=SEEDS):
    """Identical bounded public search for hybrid and deterministic arms."""
    old=seeds[domain]
    seen={ast.unparse(tree(domain,old,names=names))}
    scores=[]
    def add(source,depth):
        if source in seen or len(scores)>=LIMIT:
            return
        try:
            node=tree(domain,source,names=names)
        except (ValueError,SyntaxError):
            return
        normalized=ast.unparse(node)
        if normalized in seen:
            return
        seen.add(normalized)
        predictions=run_rows(domain,normalized,public,names=names)
        matched=[v is row[-1] for v,row in zip(predictions,public)]
        losses=sum(not m and row[-2] is row[-1] for m,row in zip(matched,public))
        scores.append(dict(source=normalized,depth=depth,passed=sum(matched),lost=losses,
                           nodes=sum(1 for _ in ast.walk(node))))
    for proposal in basic(domain,old,names=names):
        add(proposal,1)
    first=len(scores)
    for parent in scores[:first]:
        if len(scores)>=LIMIT:
            break
        for proposal in editor72.proposals(domain,parent['source'],names=names):
            add(proposal,2)
            if len(scores)>=LIMIT:
                break
    def rank(x):
        return (-x['passed'],x['lost'],x['depth'],x['nodes'],len(x['source']),x['source'])
    best=sorted(scores,key=rank)[:SHORTLIST]
    require(len(best)==SHORTLIST,'empty shortlist')
    display=sorted(best,key=lambda x:digest([domain,x['source']]))
    choices=dict(zip('ABCDE',display))
    return dict(domain=domain,source=tools70.fingerprint(old),examples=digest(public),
                examined=len(scores),first=first,inventory=digest(scores),choices=choices,
                deterministic=next(k for k,x in choices.items() if x==best[0]))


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


def decision(domain,new,report):
    return repair72.decision(domain,SEEDS[domain],new,report,totals=TOTALS)


def routine(domain,raw):
    return 'def test_value('+', '.join(NAMES[domain])+'):\n    return '+ast.unparse(tree(domain,raw))+'\n'


def manifest(domain,public,probe):
    cases=[(tuple(row[:-2]),row[-1]) for row in public]
    challenge=[(tuple(probe[:-2]),probe[-1])]
    job=dict(brief=CONTRACTS[domain],instructions=repair72.RULES,files={domain+'.py':routine(domain,SEEDS[domain])},
             needs=[],public={'test_public.py':feedback71.suite(domain,cases)},
             private={'test_extra.py':feedback71.suite(domain,challenge)})
    return dict(jobs={domain:job},final={'test_final.py':feedback71.suite(domain,cases+challenge)})
