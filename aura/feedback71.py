"""Bounded diagnostic authoring, verifier feedback and source transfer."""
import ast
import json

from .engineering import require, digest
from . import tools70 as lang, providers
from .trace66 import CONFIG

NAMES = dict(coverage=['amount','capacity','count'],cycle=['start','stop','point','size'],
             clock=['begin','end','hour','hours'])
SIZES = dict(cycle=278783,coverage=110939)
ORDER = ['cycle_create','coverage_control','coverage_guided','cycle_guided',
         'cycle_control','clock_control','clock_guided']
CONTRACTS = {
    'coverage': 'Return True exactly when count is the MINIMUM number of groups with enough space for amount units. Each group holds up to capacity units. Empty input requires zero groups. Include a partial final group. Excess and insufficient counts must both be False. Integers amount and count are nonnegative and capacity is positive.',
    'cycle': 'A sensor sweeps a circular dial. Integers start, stop and point are positions in 0..size-1 with 2 <= size <= 32. Move forward in increasing order, wrapping back to 0. Return True exactly when point is on the active arc. Include start and exclude stop. If start equals stop, the ENTIRE dial is active.',
    'clock': 'A repeating work schedule has hours slots (2 through 32). Integers begin, end and hour lie in 0..hours-1. Return True exactly when hour is on duty. Duty advances forward from begin inclusive to end exclusive, wrapping at midnight. Equal begin and end mean on duty all day.'}
RULES = ('Write one Python Boolean expression on one line. Use only the named integer parameters, '
         'integer literals 0 and 1, parentheses, + - * // %, comparisons, and/or/not, True, False or '
         'a conditional expression. No calls, imports, floats or comments. Return JSON with only '
         'the expression string. No assignment, function, markdown or explanation.')
SCHEMA = dict(type='object',required=['expression'],properties={'expression':dict(type='string')},
              additionalProperties=False)
CLOCK_BUG='begin <= hour < end'
OBSERVATIONS=[[8,16,8,24],[8,16,16,24],[22,6,23,24],[22,6,1,24],[22,6,9,24],[3,3,7,24]]


def canonical(kind, source):
    """The clock and dial share one input signature up to a one-to-one rename."""
    require(kind in NAMES and type(source) is str and source.isascii() and
            all(32<=ord(c)<=126 for c in source),'expected one ASCII expression')
    node=lang.expression(source,NAMES[kind])
    require(len(list(ast.walk(node)))<=128,'expression too complex')
    if kind!='clock':
        return source
    out=lang.substitute(node,dict(zip(NAMES['clock'],NAMES['cycle'])))
    require(len(out)<=512,'normalized expression too long')
    return out


def label(kind,source,values):
    require(kind in NAMES and len(values)==len(NAMES[kind])
            and all(type(x) is int for x in values),'invalid inputs')
    if kind=='coverage':
        n,d,k=values
        require(0<=n<2**53 and 0<d<2**31 and 0<=k<=2**53,'coverage bounds')
    else:
        require(2<=values[-1]<=32 and all(0<=i<values[-1] for i in values[:-1]),'cycle bounds')
    result=lang.compute(lang.expression(source,NAMES[kind]),dict(zip(NAMES[kind],values)))
    require(type(result) is bool,'predicate required')
    return result


def guard(domain, source, report):
    fields={'source_sha256','total','passed','false_positive','false_negative','errors','status'}
    require(set(report)==fields and domain in SIZES and
            report['source_sha256']==lang.fingerprint(source),'wrong proof identity')
    require(all(type(report[k]) is int and report[k]>=0 for k in fields-{'status','source_sha256'})
            and report['total']==SIZES[domain]==sum(report[k] for k in
                ('passed','false_positive','false_negative','errors')), 'inconsistent proof counts')
    require(report['status']==('PASS' if report['passed']==report['total'] else 'FAIL'),
            'invalid admission decision')
    return report['status']=='PASS'


def coaching(domain, failed, proof, feedback):
    require(not guard(domain,failed,proof),'already verified')
    require(set(feedback)=={'source_sha256','rows'} and
            feedback['source_sha256']==lang.fingerprint(failed),'wrong feedback source')
    rows=feedback['rows']
    require(type(rows) is list and 1<=len(rows)<=6,'no public disagreement')
    seen=set()
    for row in rows:
        require(type(row) is list and len(row)==len(NAMES[domain])+2,'invalid counterexample')
        *args,old,expected=row
        require(old is label(domain,failed,args) and type(expected) is bool and old is not expected,
                'not a disagreement')
        if domain=='cycle':
            start,stop,point,n=args
            truth=stop==start or (point-start)%n < (stop-start)%n
            require(n==5,'outside coaching domain')
        else:
            amount,capacity,count=args
            truth=(count-1)*capacity<amount<=count*capacity
            require(capacity==41,'outside coaching domain')
        require(truth is expected and tuple(args) not in seen,'bad label or duplicate')
        seen.add(tuple(args))
    return dict(parent=feedback['source_sha256'],verdict=digest(proof),rows=rows)


def release(source, proof, verify):
    require(guard('cycle',source,proof) and digest(verify(source))==digest(proof),'unverified handoff')
    rows=[]
    for args in OBSERVATIONS:
        old=label('clock',CLOCK_BUG,args)
        expected=label('cycle',source,args)
        a,b,p,n=args
        require(expected is (a==b or (p-a)%n < (b-a)%n),'inconsistent diagnostic')
        rows.append([*args,old,expected])
    require({r[-1]==r[-2] for r in rows}=={True,False},'need failures and controls')
    return dict(schema='forward-arc-full-on-equality.v1',source=source,
                source_sha256=lang.fingerprint(source),verification=digest(proof),
                consumer=digest([CONTRACTS['clock'],CLOCK_BUG,NAMES['clock']]),rows=rows)


def payload(role, *, parent=None, evidence=None):
    require(role in ORDER,'unknown role')
    kind,mode=role.split('_')
    text=CONTRACTS[kind]+'\nParameters in order: '+', '.join(NAMES[kind])+'.'
    if kind=='clock':
        require(parent is None and evidence['consumer']==digest([CONTRACTS['clock'],CLOCK_BUG,NAMES['clock']]),
                'wrong recipient')
        text+='\nFix this expression: '+CLOCK_BUG
        text+='\nMeasured [begin,end,hour,hours,current,required] rows: '+json.dumps(evidence['rows'])
        if mode=='guided':
            text+=('\nA verified tool for another project used parameters start, stop, point, size '
                   'in the corresponding order. Adapt its rule to your names: '+evidence['source'])
    elif mode!='create':
        canonical(kind,parent)
        text+='\nCorrect this rejected expression, preserving correct cases: '+parent
        if mode=='guided':
            require(evidence['parent']==lang.fingerprint(parent),'wrong coaching parent')
            text+=('\nIndependent counterexamples [parameters in order, old result, required result]: '+
                   json.dumps(evidence['rows']))
        else:
            require(evidence is None,'control received coaching')
    else:
        require(parent is None and evidence is None,'unexpected initial help')
    return providers._chat_payload(CONFIG,'You are a Python engineer implementing an exact diagnostic predicate.',
                                   text+'\n'+RULES,SCHEMA)


def routine(kind,source):
    canonical(kind,source)
    return 'def test_value('+', '.join(NAMES[kind])+'):\n    return '+ast.unparse(
        lang.expression(source,NAMES[kind]))+'\n'


def suite(kind,examples):
    lines=['import unittest',f'from {kind} import test_value','class Examples(unittest.TestCase):']
    for i,(inputs,want) in enumerate(examples):
        lines.extend([f'    def test_case_{i}(self):',f'        self.assertIs(test_value{inputs!r}, {want!r})'])
    return '\n'.join(lines)+'\n'


def manifest(kind, original, *, needs=None):
    if kind=='coverage':
        public=[((7,4,1),False),((0,7,1),False),((21,7,3),True),((4,7,1),True)]
        private=[((99,12,9),True),((66,11,7),False),((44,24,1),False)]
    else:
        public=[((6,2,7,8),True),((2,4,3,8),True),((1,1,6,8),True),((2,4,4,8),False)]
        private=[((26,4,0,32),True),((7,2,5,12),False),((3,3,3,9),True)]
    return dict(brief=CONTRACTS[kind],instructions=RULES,files={kind+'.py':routine(kind,original)},
                public={'test_'+kind+'.py':suite(kind,public)},
                private={'test_extra_'+kind+'.py':suite(kind,private)},needs=needs or [])


def jobs(lane, old):
    if lane=='main':
        tasks=dict(cycle=manifest('cycle','False'),clock=manifest('clock',CLOCK_BUG,needs=['cycle']))
        final=('import unittest, clock, cycle\nclass Integrated(unittest.TestCase):\n'
               '    def test_every_slot(self):\n'
               '        for size in range(2,33):\n'
               '            for a in range(size):\n'
               '                for b in range(size):\n'
               '                    for p in range(size):\n'
               '                        self.assertIs(clock.test_value(a,b,p,size), cycle.test_value(a,b,p,size))\n')
    else:
        kind=lane.split('_')[0]
        source={'cycle':'False','coverage':old,'clock':CLOCK_BUG}[kind]
        tasks={kind:manifest(kind,source)}
        final=suite(kind,[((0,1,0),True)] if kind=='coverage' else [((1,0,0,2),False)])
    return dict(jobs=tasks,final={'test_integrated.py':final})
