"""Select observations by new disagreements. Keep changes accountable to measured rows."""
import ast
from itertools import combinations,product
import json
from . import hybrid73,repair72,feedback71,providers,tools70
from .engineering import require,digest
from .trace66 import CONFIG

NAMES=dict(prescale=['ticks','divisor','reading'],jitter=['sample','target','tolerance'],
           strobe=['tick','start','width','period'],stride=['row','col','width','offset'])
TOTALS=dict(prescale=13475,jitter=9216,strobe=16996,stride=59904)
CONTRACTS={
'prescale':'A divider reports ticks divided by divisor rounded to the nearest integer. Exact ties round up. Return True iff reading is that result. ticks 0..48, divisor 2..12, reading 0..24.',
'jitter':'Return True iff the sample is within tolerance of target, whether early or late, including the two limits. sample and target 0..31, tolerance 0..8.',
'strobe':'A pulse is high for exactly width consecutive ticks starting at start inclusive and wrapping around the period. Return True iff tick is high. period 3..16, tick and start 0..period-1, width 1..period-1.',
'stride':'Image pixels occupy one byte each. Pad each row at the end to the next EVEN byte length, with no padding when already even. Return True iff offset is the byte location of pixel (row,col), starting at zero. row 0..7, width 1..12, col 0..width-1, offset 0..95.'}
SEEDS=dict(prescale='reading == ticks // divisor',jitter='sample == target',
           strobe='start <= tick < width',stride='offset == row + col')
INPUTS={
'prescale':[[3,2,2],[3,2,1],[4,2,2],[6,3,2],[0,5,1],[9,3,4],[6,4,2]],
'jitter':[[8,6,2],[10,9,1],[8,8,0],[12,6,2],[4,4,3],[20,11,4],[4,6,2]],
'strobe':[[4,3,3,10],[6,5,2,12],[0,0,3,7],[2,0,3,8],[7,3,2,9],[8,2,4,10],[0,7,3,8]],
'stride':[[2,1,4,9],[3,0,6,18],[0,1,4,1],[0,0,2,0],[1,2,6,12],[3,2,8,5],[2,1,5,13]]}
ALTERNATIVES={
'prescale':dict(A='reading == (ticks + 1) // divisor',
                B='reading == (ticks + divisor - 1) // divisor',
                C='reading == (ticks + divisor // 2) // divisor',
                D='reading == ticks // divisor + (ticks % divisor == 1)'),
'jitter':dict(A='target - tolerance <= sample <= target + tolerance',
              B='sample - target <= tolerance',
              C='target <= sample <= target + tolerance',
              D='sample == target or sample - target == tolerance'),
'strobe':dict(A='start <= tick < start + width',
              B='tick - start < width',
              C='start <= tick <= start + width',
              D='(tick - start) % period < width'),
'stride':dict(A='offset == row * width + col',
              B='offset == row * (width + width % 2) + col',
              C='offset == row * (width - width % 2) + col',
              D='offset == row * (width + 2 * (width % 2)) + col')}
DESCRIPTIONS={
'prescale':['Add one tick before integer division.','Round every fractional value up.',
            'Increase the quotient at half a divisor or beyond.','Increase the quotient only for remainder one.'],
'jitter':['Accept both early and late samples within the limit.','Only reject excessive lateness.',
          'Allow limited lateness and no early sample.','Accept exact time or exactly the maximum delay.'],
'strobe':['Use a nonwrapping interval from start of length width.','Check only the upper bound at start plus width.',
          'Include both start and start plus width without wrapping.','Use a cyclic interval ending before the tick at distance width.'],
'stride':['Use the unpadded row width.','Round odd row lengths up by one byte.',
          'Round odd row lengths down by one byte.','Add two padding bytes to every odd row.']}
CORRECT=dict(prescale='C',jitter='A',strobe='D',stride='B')
ORDER={d:(['fixed','active'] if i%2==0 else ['active','fixed']) for i,d in enumerate(NAMES)}
ARMS=dict(prescale=['ai','det','hybrid'],jitter=['hybrid','det','ai'],
          strobe=['det','ai','hybrid'],stride=['hybrid','ai','det'])


def space(d):
    if d=='prescale':
        yield from product(range(49),range(2,13),range(25))
    elif d=='jitter':
        yield from product(range(32),range(32),range(9))
    elif d=='strobe':
        for p in range(3,17):
            yield from product(range(p),range(p),range(1,p),[p])
    else:
        require(d=='stride','unknown domain')
        for w in range(1,13):
            yield from product(range(8),range(w),[w],range(96))


def tree(d,source):
    return hybrid73.tree(d,source,names=NAMES)


def outputs(d,source,rows):
    return hybrid73.run_rows(d,source,rows,names=NAMES)


def scores(d,rows):
    return {k:sum(v is r[-1] for v,r in zip(outputs(d,src,rows),rows))
            for k,src in ALTERNATIVES[d].items()}


def rank(d,counts):
    return min(counts,key=lambda k:(-counts[k],len(ALTERNATIVES[d][k]),k))


def predictions(d,x):
    return {k:outputs(d,src,[x+[None,None]])[0] for k,src in ALTERNATIVES[d].items()}


def investigate(d,policy,public,measure):
    require(policy in ('fixed','active') and [r[:-2] for r in public]==INPUTS[d][:6],'bad panel')
    initial=scores(d,public)
    require(set(initial.values())=={6},'expected ambiguous hypotheses')
    reserved=set(map(tuple,INPUTS[d]))
    grid=sorted((x for x in space(d) if x not in reserved),key=lambda x:digest([d,x]))
    blanks=[[*x,None,None] for x in grid]
    matrix={k:outputs(d,src,blanks) for k,src in ALTERNATIVES[d].items()}
    rows=list(public)
    steps=[]
    used=set()
    separated=set()
    for _ in range(2):
        counts=scores(d,rows)
        leaders=[k for k,n in counts.items() if n==max(counts.values())]
        fresh=[p for p in combinations(leaders,2) if p not in separated]
        def gain(i):
            return sum(matrix[a][i]!=matrix[b][i] for a,b in fresh)
        indices=(i for i in range(len(grid)) if i not in used)
        if policy=='active':
            if not fresh:
                break
            idx=max(indices,key=gain)
            if gain(idx)==0:
                break
        else:
            idx=next(indices)
        used.add(idx)
        x=list(grid[idx])
        pred={k:col[idx] for k,col in matrix.items()}
        step=dict(input=x,predictions=pred,leaders=leaders,novel=gain(idx))
        row=measure(x)
        require(digest(row[:-2])==digest(x) and type(row[-1]) is bool
                and type(row[-2]) is bool and outputs(d,SEEDS[d],[row])[0] is row[-2],'wrong observation')
        steps.append(dict(step,row=row))
        rows.append(row)
        separated.update((a,b) for a,b in combinations(pred,2) if pred[a]!=pred[b])
    final=scores(d,rows)
    return dict(domain=d,policy=policy,public=digest(public),initial=rank(d,initial),steps=steps,
                scores=final,selected=rank(d,final))


def adjudicate(d,initial,revision,panel):
    """Change a diagnosis only on a new, cited counterexample and consistent replacement."""
    require(panel['domain']==d and initial in ALTERNATIVES[d],'invalid hypothesis')
    steps=panel['steps']
    effective=initial
    status='INVALID_REVISION'
    proof=None
    if (type(revision) is dict and set(revision)=={'choice','witness'}
        and revision['choice'] in list('ABCD') and type(revision['witness']) is int):
        new,n=revision['choice'],revision['witness']
        if new==initial and n==0:
            status='KEPT'
        elif new!=initial:
            status='UNSUPPORTED_CHANGE'
            if 1<=n<=len(steps):
                s=steps[n-1]
                pred=predictions(d,s['input'])
                want=s['row'][-1]
                if (pred[initial] is not want and pred[new] is want
                        and all(predictions(d,r['input'])[new] is r['row'][-1] for r in steps)):
                    proof=dict(witness=n,input=s['input'],previous=pred[initial],replacement=pred[new],required=want)
                    effective=new
                    status='SUPPORTED_CHANGE'
    return dict(initial=initial,revision=revision,effective=effective,status=status,proof=proof,
                verified=effective==CORRECT[d] and status!='INVALID_REVISION')


def request(d,stage,public,*,panel=None,prior=None,decision=None):
    text=(CONTRACTS[d]+'\nCurrent expression: '+SEEDS[d]+'\nMeasurements ['+
          ', '.join(NAMES[d]+['current','required'])+']:\n'+json.dumps(public,separators=(',',':')))
    letters=list('ABCD')
    fields=dict(choice=dict(type='string',enum=letters))
    if stage!='initial':
        require(panel['domain']==d and panel['public']==digest(public),'wrong evidence')
        text+='\nNew measurements:'
        for i,s in enumerate(panel['steps'],1):
            text+=f"\nRow {i}: "+json.dumps(s['row'],separators=(',',':'))
    if stage in ('initial','diagnosis'):
        require(decision is None,'no private feedback')
        text+='\nWhich correction best describes the required behavior?\n'
        text+='\n'.join(k+'. '+name for k,name in zip(letters,DESCRIPTIONS[d]))
        if stage=='initial':
            require(panel is None and prior is None,'blind first answer')
            text+='\nReturn choice as a letter.'
        else:
            require(prior in letters,'missing prior')
            fields['witness']=dict(type='integer',enum=list(range(len(panel['steps'])+1)))
            text+=f'\nYour original choice was {prior}. If it fits, keep it and return witness 0. '
            text+='Change only if a new measurement contradicts it. Cite that new row number in witness. Return choice and witness.'
    else:
        require(stage in ('ai','hybrid') and decision['verified'] and decision['effective']==CORRECT[d],
                'unverified diagnosis')
        text+='\nVerified correction: '+DESCRIPTIONS[d][letters.index(decision['effective'])]
        if stage=='ai':
            text+='\nRepair every case. '+repair72.RULES
            fields=dict(expression=dict(type='string'))
        else:
            count=6+len(panel['steps'])
            text+='\nSelect one complete solution. Scores only cover measurements.\n'
            text+='\n'.join(f"{k} ({panel['scores'][k]}/{count}) {src}" for k,src in ALTERNATIVES[d].items())
            text+='\nReturn choice as a letter.'
    schema=dict(type='object',required=list(fields),properties=fields,additionalProperties=False)
    return providers._chat_payload(CONFIG,'You are a Python engineer. Return only the requested JSON object.',text,schema)


def select(d,arm,reply,panel):
    require(panel['domain']==d,'crossed panel')
    if arm=='ai':
        require(type(reply) is dict and set(reply)=={'expression'},'invalid expression response')
        raw=reply['expression']
        tree(d,raw)
        return raw,None
    if arm=='hybrid':
        require(type(reply) is dict and set(reply)=={'choice'} and reply['choice'] in list('ABCD'),'invalid choice')
        key=reply['choice']
    else:
        require(arm=='det' and reply is None,'unexpected model')
        key=rank(d,panel['scores'])
    return ALTERNATIVES[d][key],key


def decision(d,new,grade,exposed):
    require(9<=len(exposed)<=11 and len(set(map(tuple,exposed)))==len(exposed)
            and set(map(tuple,INPUTS[d]))<=set(map(tuple,exposed)),'bad exposure union')
    return repair72.decision(d,SEEDS[d],new,grade,totals={d:(TOTALS[d],TOTALS[d]-len(exposed))})


def routine(d,raw):
    return 'def test_value('+', '.join(NAMES[d])+'):\n    return '+ast.unparse(tree(d,raw))+'\n'


def artifact(task,data):
    return {task+'.py':'DATA = '+repr(json.dumps(data,separators=(',',':'),sort_keys=True))+'\n'}


def verified_record(q,task):
    """Consume only the exact predecessor source which passed independent queue QA."""
    state=q.snapshot()
    t=state['tasks'][task]
    require(t['state']=='VERIFIED' and len(t['history'])==1,'unverified predecessor')
    rec=t['history'][0]
    src=t['proposal']['files']
    require(rec['status']=='PASS' and rec['candidate']==digest(src) and
            t['proposal']['ticket']==t['ticket']==rec['ticket'] and rec['reviewer']=='independent-qa',
            'changed predecessor')
    text=src[task+'.py']
    require(text.startswith('DATA = '),'unexpected module')
    data=providers._decode(ast.literal_eval(text[7:]))
    require(src==artifact(task,data),'noncanonical predecessor')
    return data


def record_job(name,needs,brief,private):
    prelude=('import unittest, json\nfrom '+name+' import DATA\nclass Receipt(unittest.TestCase):\n'
             '    def test_record(self):\n        r=json.loads(DATA)\n        self.assertTrue(r)\n')
    return dict(brief=brief,instructions='Produce a checked data record for the successor.',
                files=artifact(name,{}),needs=needs,public={'test_'+name+'.py':prelude},
                private={'test_'+name+'_qa.py':prelude+private})


def manifest(d,policy,arm,rows,probe,*,study=None):
    """Bind the queue QA suites to the selected family of measurement contracts."""
    if study is None:
        import sys
        study = sys.modules[__name__]
    # Hidden suites bind the instrument to the contract. They are absent from worker packets.
    qa=f"""        self.assertEqual((r['domain'], r['policy'], r['public']),({d!r},{policy!r},{digest(rows)!r}))
        self.assertTrue(0 <= len(r['steps']) <= 2)
        seen={study.INPUTS[d]!r}
        for s in r['steps']:
            x=s['input']
            self.assertNotIn(x,seen)
            seen.append(x)
            {', '.join(study.NAMES[d])}=x
            self.assertEqual(s['row'],x+[({study.SEEDS[d]}),({study.ALTERNATIVES[d][study.CORRECT[d]]})])
            if r['policy']=='active':
                self.assertGreater(s['novel'],0)
"""
    jobs={'investigate':record_job('investigate',[],study.CONTRACTS[d],qa)}
    needs=['investigate']
    joined='from investigate import DATA as OBS\n'
    diag_check=''
    if arm!='det':
        qa=f"""        self.assertEqual(r['effective'],{study.CORRECT[d]!r})
        self.assertIs(r['verified'],True)
        if r['initial']!=r['effective']:
            proof=r['proof']
            self.assertNotEqual(proof['previous'],proof['required'])
            self.assertEqual(proof['replacement'],proof['required'])
"""
        jobs['diagnose']=record_job('diagnose',['investigate'],'Check the proposed correction and witness.',qa)
        needs.append('diagnose')
        joined+='from diagnose import DATA as DIAG\n'
        diag_check="""        diag=json.loads(DIAG)
        if diag['proof']:
            p=diag['proof']
            self.assertEqual(obs['steps'][p['witness']-1]['row'][:-2],p['input'])
            self.assertIs(test_value(*p['input']),p['required'])
"""
    cases=[(tuple(x[:-2]),x[-1]) for x in rows]
    hidden=[(tuple(probe[:-2]),probe[-1])]
    jobs['repair']=dict(brief=study.CONTRACTS[d],instructions=repair72.RULES,needs=needs,
        files={d+'.py':study.routine(d,study.SEEDS[d])},public={'test_public.py':feedback71.suite(d,cases)},
        private={'test_probe.py':feedback71.suite(d,hidden)})
    joined+='import json, unittest\nfrom '+d+' import test_value\n'
    joined+="""class Joined(unittest.TestCase):
    def test_handoff(self):
        obs=json.loads(OBS)
        self.assertTrue(obs)
        for s in obs['steps']:
            self.assertIs(test_value(*s['input']),s['row'][-1])
"""+diag_check
    return dict(jobs=jobs,final={'test_joined.py':joined})
