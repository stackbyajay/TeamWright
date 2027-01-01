"""Paired independent reconstruction with an immutable public failure record."""
import ast
import json

from . import feedback71, hybrid73, providers, repair72, selftest77 as prior
from .engineering import digest, require
from .investigation75 import record_job, verified_record
from .trace66 import CONFIG

FRESH=['weave','mirror','fade','turn','stripe','ramp']
HISTORY=['signmag','serpent','chroma','gate','lanes','planar']
REUSE=['center','slew']
DOMAINS=FRESH+HISTORY+REUSE
ARMS=['visible','blind']
ORDER={d:(['reuse'] if d in REUSE else ARMS[::(-1 if i%2 else 1)]) for i,d in enumerate(DOMAINS)}
NAMES=dict(weave=['row','height','slot'],mirror=['index','length','mapped'],
           fade=['left','right','step','span','output'],turn=['end','guard','start'],
           stripe=['word','banks','bank'],ramp=['tick','peak','hold','speed'])
TOTALS=dict(weave=1239,mirror=3690,fade=35937,turn=3087,stripe=3360,ramp=13500)
SEEDS=dict(weave='slot == row // 2 + (height // 2 if row % 2 else 0)',
           mirror='mapped == index % length',
           fade='output == (left * step + right * (span - step)) // span',
           turn='start > end + guard + 1',
           stripe='bank == word % banks',
           ramp='speed == (tick if tick < peak else peak)')
CONTRACTS={
  'weave':'The display transmits all even numbered rows first in ascending order, then odd rows ascending. Number rows and transmission slots from zero. True iff row is transmitted in slot. height 2..15, row and slot 0..height-1.',
  'mirror':'Reflect an array index at both ends repeatedly without duplicating the endpoints. Index zero corresponds to element zero and positive indices initially move right. True iff mapped is its element. length 2..13, index -20..20, mapped 0..length-1.',
  'fade':'Integer linear PCM crossfade. At step zero use left. At step span use right. Interpolate linearly between them and round the final value down toward negative infinity. True iff output is the mixed sample. span 1..6, step 0..span, left, right and output -5..5.',
  'turn':'A half-duplex link sends its last bit during tick end. After that tick, guard complete ticks must remain idle before a receiver may start. True iff start is a legal receiver start tick. No wrap. end and start 0..20, guard 0..6.',
  'stripe':'Consecutive pairs of words go to successive memory banks, wrapping after the final bank. Words zero and one go to bank zero. True iff bank holds word. word 0..95, banks 2..8, bank 0..banks-1.',
  'ramp':'At tick zero motor speed is zero. Increase by one per tick to peak, maintain peak for hold additional ticks after first reaching it, then decrease by one per tick to zero and stay there. True iff speed matches at tick. peak 1..9, hold 0..5, tick 0..24, speed 0..9.'}
INPUTS=dict(
 weave=[[1,5,3],[1,5,2],[3,5,4],[0,3,0],[4,5,2],[5,6,5],[1,2,1],[2,4,3]],
 mirror=[[-1,4,1],[-1,4,3],[4,4,2],[6,4,0],[0,2,0],[3,4,3],[-7,3,1],[9,5,0]],
 fade=[[4,0,0,2,4],[4,0,0,2,0],[-3,2,1,3,-2],[0,5,3,3,5],[1,2,1,2,1],[-2,-2,0,1,-2],[2,5,1,3,4],[-1,0,1,2,0]],
 turn=[[3,2,5],[3,2,6],[0,0,0],[0,0,1],[1,4,2],[8,3,11],[20,1,20],[12,2,18]],
 stripe=[[1,3,0],[1,3,1],[2,3,1],[4,3,2],[6,3,0],[0,4,0],[8,4,1],[11,2,1]],
 ramp=[[5,3,1,2],[5,3,1,3],[0,4,0,0],[2,4,0,2],[4,4,3,4],[7,4,3,4],[8,4,3,3],[12,3,0,1]])
PROBES=dict(weave=[5,9,7],mirror=[-9,6,1],fade=[-5,5,1,4,-3],turn=[6,1,8],stripe=[9,3,1],ramp=[13,5,2,0])
for _d in HISTORY+REUSE:
    for _dst,_src in [(NAMES,prior.NAMES),(TOTALS,prior.TOTALS),(SEEDS,prior.SEEDS),
                      (CONTRACTS,prior.CONTRACTS),(INPUTS,prior.INPUTS)]:
        _dst[_d]=_src[_d]
SYSTEM=prior.SYSTEM
RULES=prior.RULES
FORMAT=prior.FORMAT


def outputs(d,raw,rows):
    return hybrid73.run_rows(d,raw,rows,names=NAMES)


def routine(d,raw):
    body=hybrid73.tree(d,raw,names=NAMES)
    return 'def test_value('+', '.join(NAMES[d])+'):\n    return '+ast.unparse(body)+'\n'


def panel(d,rows):
    require(d in DOMAINS and type(rows) is list and len(rows)==8,'invalid public rows')
    require(all(type(r) is list and len(r)==len(NAMES[d])+2 and all(type(x) is int for x in r[:-2])
                and type(r[-1]) is bool and type(r[-2]) is bool for r in rows),'row types')
    require([r[:-2] for r in rows]==INPUTS[d] and len({tuple(r[:-2]) for r in rows})==8,'wrong public inputs')
    missed=[i+1 for i,r in enumerate(rows) if r[-2]!=r[-1]]
    require(0<len(missed)<8 and {x[-1] for x in rows}=={False,True},'no usable public failure')
    return dict(domain=d,contract=CONTRACTS[d],names=NAMES[d],rows=rows,failed=missed)


def packet(d,public,method,draft,route):
    require(method in ORDER[d] and digest(panel(d,public['rows']))==digest(public),'bad panel or method')
    require(outputs(d,draft,public['rows'])==[r[-2] for r in public['rows']],'wrong prior outputs')
    if method=='reuse':
        require(route['action']=='REUSE','tool not verified')
        return dict(public,tool=digest(route))
    require(route['action']=='COMPARE','do not generate for known tools')
    return dict(public,source=draft) if method=='visible' else dict(public)


def prompt(data):
    d=data['domain']
    clean=panel(d,data['rows'])
    require(set(data) in (set(clean),set(clean)|{'source'}) and
            digest(clean)==digest({k:data[k] for k in clean}),'unexpected model information')
    lines=[clean['contract'],'Public measurements ['+', '.join(clean['names']+['actual','required'])+']:',
           json.dumps(clean['rows'],separators=(',',':')),
           'First failed row (1-based): '+str(clean['failed'][0])]
    if 'source' in data:
        lines.append('Faulty expression: '+data['source'])
    lines+=['Write a complete replacement predicate. Fix the first failure and satisfy every legal input. Preserve passing results.',
            RULES+' Return a JSON object with only the string field answer. Use ABSTAIN if unsure.']
    return providers._chat_payload(CONFIG,SYSTEM,'\n'.join(lines),FORMAT)


def manifest(d,data,probe):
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


def reopen(q,expected):
    verified=verified_record(q,'observe')
    require(digest(verified)==digest(expected),'handoff changed')
    return verified


def grade(d,old,new,proof):
    return repair72.decision(d,old,new,proof,totals={d:(TOTALS[d],TOTALS[d]-9)})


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
