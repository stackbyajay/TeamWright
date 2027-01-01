"""Self-test a proposed predicate using a public contract. No hidden tests enter this module."""
import ast
import json
from itertools import permutations, product

from . import feedback71, hybrid73, independent76, providers, repair72, tools70
from .engineering import digest, require
from .investigation75 import record_job, verified_record
from .trace66 import CONFIG


FRESH = ['signmag', 'serpent', 'chroma', 'gate', 'bucket', 'center']
HISTORY = dict(slew='slew_active_ai', lanes='lanes_active_ai', planar='planar_fixed_ai')
METHODS = ('plain', 'exact', 'hybrid')
_ROTATIONS = list(permutations(METHODS))
ORDER = {d:list(_ROTATIONS[i]) for i,d in enumerate(FRESH)}
ORDER.update({d:list(METHODS[i:]+METHODS[:i]) for i,d in enumerate(HISTORY)})

NAMES = dict(signmag=['code','flag','value'], serpent=['row','col','width','pos'],
             chroma=['width','height','size'], gate=['sample','threshold','output'],
             bucket=['held','added','cap','need','left'], center=['period','width','tick'])
TOTALS = dict(signmag=8060, serpent=59904, chroma=107355, gate=8649, bucket=196320, center=5198)
SEEDS = dict(signmag='value == (code if code < flag else code - 2 * flag)',
             serpent='pos == row * width + col', chroma='size == width * height + width * height // 2',
             gate='output == (sample if sample > threshold or sample < -threshold else 0)',
             bucket='left == held + added - need', center='tick < width')
CONTRACTS = {
    'signmag': 'An unsigned register uses sign-magnitude encoding. flag is the sign bit with numeric weight 2, 4, 8, 16 or 32. The lower bits encode magnitude. A set sign bit means negative. Both zero encodings mean zero. Return True iff value is the decoded integer. code 0..2*flag-1, value -32..32.',
    'serpent': 'LEDs are connected row by row starting at the top left. Even rows run left to right, odd rows right to left. Coordinates and positions start at zero. Return True iff pos is the linear address at (row,col). row 0..7, width 1..12, col 0..width-1, pos 0..95.',
    'chroma': 'An 8-bit planar YUV420 image has one byte of luma per pixel and two chroma planes. Each chroma plane uses one byte per 2 by 2 block including partial blocks on the right and bottom edges. No row padding. Return True iff size is the total bytes. width 1..17, height 1..15, size 0..420.',
    'gate': 'A soft audio gate reduces the magnitude of a signed sample by threshold, stopping at zero. Preserve the sign if the result is nonzero. Return True iff output is the result. sample and output -15..15, threshold 0..8.',
    'bucket': 'A token bucket starts with held tokens. Add added tokens without exceeding cap. Then consume need tokens only if the refilled bucket contains at least need. Otherwise consume nothing. Return True iff left is the final count. cap 1..12, held and left 0..cap, added 0..15, need 1..15.',
    'center': 'A PWM generator places a contiguous run of width high ticks in the center of one period. Divide the remaining idle ticks evenly, placing any unpaired idle tick AFTER the high run. Tick indices start at zero. Return True iff tick is high. period 2..24, width 0..period, tick 0..period-1.'
}
# Eight public inputs. Expected values come only from the independent instrument.
INPUTS = dict(
    signmag=[[4,4,0],[4,4,-4],[7,4,-3],[2,4,2],[0,2,0],[9,8,-7],[11,8,-3],[15,8,7]],
    serpent=[[1,0,4,7],[1,0,4,4],[1,3,4,4],[0,3,5,3],[2,0,3,6],[3,1,5,16],[5,0,1,5],[7,2,4,30]],
    chroma=[[3,3,17],[3,3,13],[4,2,12],[1,2,3],[1,2,4],[2,5,16],[6,5,46],[1,1,3]],
    gate=[[5,2,3],[5,2,5],[-6,2,-4],[-6,2,-8],[2,2,0],[1,4,0],[-3,0,-3],[0,1,1]],
    bucket=[[4,3,5,2,3],[4,3,5,2,5],[1,1,6,3,2],[1,1,6,3,0],[1,4,5,5,0],[2,2,5,1,3],[0,0,2,1,0],[3,2,4,5,0]],
    center=[[8,2,0],[8,2,3],[8,2,5],[7,2,2],[7,2,4],[6,6,5],[6,0,0],[5,1,2]])
for _d in HISTORY:
    for _dst,_src in [(NAMES,independent76.NAMES),(TOTALS,independent76.TOTALS),(SEEDS,independent76.SEEDS)]:
        _dst[_d] = _src[_d]
    _idx = 'ABCD'.index(independent76.CORRECT[_d])
    CONTRACTS[_d] = independent76.CONTRACTS[_d]+' Verified behavior: '+independent76.DESCRIPTIONS[_d][_idx]
INPUTS.update(slew=independent76.INPUTS['slew'][:6]+[[1,7,5,6],[11,6,2,6]],
              lanes=independent76.INPUTS['lanes'][:6]+[[4,5,4],[10,19,11]],
              planar=independent76.INPUTS['planar'][:6]+[[12,5,9,3],[15,5,8,31]])

RULES = repair72.RULES.split('Return JSON')[0].strip()
SYSTEM = 'You repair Python predicates. Return only the requested JSON object.'
FORMAT = dict(type='object',required=['answer'],additionalProperties=False,
              properties={'answer':dict(type='string')})


def space(d):
    if d=='signmag':
        for f in (2,4,8,16,32):
            yield from product(range(2*f),[f],range(-32,33))
    elif d=='serpent':
        for w in range(1,13):
            yield from product(range(8),range(w),[w],range(96))
    elif d=='chroma':
        yield from product(range(1,18),range(1,16),range(421))
    elif d=='gate':
        yield from product(range(-15,16),range(9),range(-15,16))
    elif d=='bucket':
        for cap in range(1,13):
            yield from product(range(cap+1),range(16),[cap],range(1,16),range(cap+1))
    elif d=='center':
        for p in range(2,25):
            yield from product([p],range(p+1),range(p))
    else:
        require(d in HISTORY,'unknown domain')
        yield from independent76.space(d)


def tree(d,source):
    return hybrid73.tree(d,source,names=NAMES)


def outputs(d,source,rows):
    return hybrid73.run_rows(d,source,rows,names=NAMES)


def routine(d,source):
    return 'def test_value('+', '.join(NAMES[d])+'):\n    return '+ast.unparse(tree(d,source))+'\n'


def recognized(reply):
    """A malformed wire reply, a declined task and an editable syntax error are distinct."""
    if type(reply) is not dict or set(reply)!={'answer'}:
        return None,'INVALID_RESPONSE'
    raw = reply['answer']
    if type(raw) is not str or not 0<len(raw)<=512 or any(not 32<=ord(c)<127 for c in raw):
        return None,'INVALID_RESPONSE'
    if raw=='ABSTAIN':
        return None,'ABSTAINED'
    return raw,'OK'


def public_panel(d,rows):
    require(type(rows) is list and len(rows)==8 and all(type(r) is list and len(r)==len(NAMES[d])+2
            and type(r[-1]) is bool and type(r[-2]) is bool for r in rows),'malformed public panel')
    require(digest([r[:-2] for r in rows])==digest(INPUTS[d]) and
            len(set(map(tuple,INPUTS[d])))==8,'unrecognized inputs')
    require(outputs(d,SEEDS[d],rows)==[r[-2] for r in rows] and
            {r[-1] is r[-2] for r in rows}=={True,False},'unusable seed')
    return dict(domain=d,contract=CONTRACTS[d],names=NAMES[d],seed=SEEDS[d],rows=rows)


def observe(d,rows,raw):
    """Route from public measurements alone. No hidden outcome can buy another call."""
    panel=public_panel(d,rows)
    require(recognized({'answer':raw})==(raw,'OK') and raw is not None,'invalid draft')
    report=dict(domain=d,panel=digest(panel),draft=raw,source=tools70.fingerprint(raw),
                status='GRAMMAR',results=[],failed=[],eligible=True)
    try:
        values=outputs(d,raw,rows)
    except (ValueError,SyntaxError,ArithmeticError,RecursionError):
        return report
    failed=[i for i,(y,r) in enumerate(zip(values,rows),1) if y is not r[-1]]
    return dict(report,status='MISMATCH' if failed else 'CLEAN',results=values,
                failed=failed,eligible=bool(failed))


def trace(d,raw,x):
    """Evaluate bounded arithmetic subexpressions in isolation, even for untaken branches."""
    env=dict(zip(NAMES[d],x,strict=True))
    facts=[]
    for node in ast.walk(tree(d,raw)):
        if type(node) not in (ast.BinOp,ast.Compare,ast.IfExp,ast.BoolOp):
            continue
        try:
            value=eval(compile(ast.Expression(node),'<checked arithmetic>','eval'),{'__builtins__':{}},env)
        except ArithmeticError:
            value=None
        facts.append([ast.unparse(node)[:100],value])
        if len(facts)==6:
            break
    return facts


def feedback(d,rows,report,method):
    require(method in METHODS and digest(report)==digest(observe(d,rows,report['draft']))
            and report['eligible'],'unapproved coaching')
    if method=='plain':
        return {}
    if report['status']=='GRAMMAR':
        message=dict(error='Draft violates the required one-line expression grammar.')
        if method=='hybrid':
            try:
                nodes=list(ast.walk(ast.parse(report['draft'],mode='eval').body))
                issues={type(n).__name__ for n in nodes if type(n) not in tools70.NODES}
                if any(isinstance(n,ast.Constant) and (type(n.value) not in (int,bool)
                       or n.value not in (0,1,2)) for n in nodes):
                    issues.add('invalid literal')
                if any(isinstance(n,ast.Name) and n.id not in NAMES[d] for n in nodes):
                    issues.add('unknown name')
                if '#' in report['draft']:
                    issues.add('comment')
                if len(nodes)>127:
                    issues.add('excessive expression size')
                message['disallowed']=sorted(issues)
            except (ValueError,SyntaxError,RecursionError):
                message['disallowed']=['invalid syntax']
        return message
    first=report['failed'][0]
    row=rows[first-1]
    note=dict(row=first,inputs=dict(zip(NAMES[d],row[:-2])),actual=report['results'][first-1],required=row[-1])
    if method=='exact':
        return note
    correct=[i for i in range(1,len(rows)+1) if i not in report['failed']]
    if correct:
        note['preserve_row']=min(correct,key=lambda i:sum(abs(a-b) for a,b in zip(rows[i-1][:-2],row[:-2])))
    note.update(failed_rows=report['failed'],outputs_by_row=report['results'],
                independent_subexpressions=trace(d,report['draft'],row[:-2]))
    return note


def prompt(d,rows,method=None,report=None):
    panel=public_panel(d,rows)
    text=(panel['contract']+'\nOriginal predicate: '+SEEDS[d]+'\nPublic measurements ['+
          ', '.join(NAMES[d]+['original','required'])+']:\n'+json.dumps(rows,separators=(',',':')))
    if method is None:
        require(report is None,'first attempt is blind')
        text+='\nReplace the faulty predicate. Satisfy every legal input.'
    else:
        note=feedback(d,rows,report,method)
        text+='\nFirst draft: '+report['draft']+'\nReview this draft once. Correct it for all inputs. Preserve correct results.'
        if note:
            text+='\nPublic test feedback: '+json.dumps(note,separators=(',',':'))
        if method=='hybrid' and report['failed']:
            text+='\nSubexpressions were evaluated separately on the first failed row. Check every failed row and preserve passing rows.'
    text+='\n'+RULES+' Return a JSON object with only the string field answer. Use ABSTAIN if unsure.'
    return providers._chat_payload(CONFIG,SYSTEM,text,FORMAT)


def manifest(d,rows,method,probe):
    panel=public_panel(d,rows)
    require(method in METHODS,'unknown arm')
    qa=f"""        self.assertEqual(r['domain'],{d!r})
        self.assertEqual(r['panel'],{digest(panel)!r})
        self.assertIs(type(r['draft']),str)
        self.assertEqual(r['method'],{method!r})
        self.assertIn(r['status'],['CLEAN','MISMATCH','GRAMMAR'])
        self.assertEqual(r['eligible'],r['status']!='CLEAN')
        if r['status']!='GRAMMAR':
            self.assertEqual(len(r['results']),8)
            expected={[r[-1] for r in rows]!r}
            bad=[i+1 for i,x in enumerate(r['results']) if x is not expected[i]]
            self.assertEqual(bad,r['failed'])
            self.assertEqual(bool(bad),r['eligible'])
"""
    test=record_job('selftest',[],CONTRACTS[d],qa)
    visible=[(tuple(r[:-2]),r[-1]) for r in rows]
    private=[(tuple(probe[:-2]),probe[-1])]
    repair=dict(brief=CONTRACTS[d],instructions=RULES,files={d+'.py':routine(d,SEEDS[d])},
                needs=['selftest'],public={'test_public.py':feedback71.suite(d,visible)},
                private={'test_probe.py':feedback71.suite(d,private)})
    join=f"""import json,unittest
from selftest import DATA
from {d} import test_value
class Joined(unittest.TestCase):
    def test_measured(self):
        record=json.loads(DATA)
        self.assertEqual(record['method'],{method!r})
        self.assertEqual(record['panel'],{digest(panel)!r})
        for point,want in {visible!r}:
            self.assertIs(test_value(*point),want)
"""
    return dict(jobs=dict(selftest=test,repair=repair),final={'test_joined.py':join})


def reviewed(q,d,rows,method,original):
    record=verified_record(q,'selftest')
    require(digest(record)==digest(dict(observe(d,rows,original),method=method)),'changed public evidence')
    return {k:v for k,v in record.items() if k!='method'}


def verdict(d,old,new,grade):
    return repair72.decision(d,old,new,grade,totals={d:(TOTALS[d],TOTALS[d]-9)})
