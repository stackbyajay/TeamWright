"""Compare two equal-size feedback policies and reject per-input regressions."""
import ast
import json
from .engineering import digest, require
from . import providers, feedback71, tools70 as lang
from .trace66 import CONFIG

SEEDS = {
    'burst':'address // width == (address + length) // width',
    'roundeven':'reading == (numerator + divisor // 2) // divisor',
    'saturate':'reported == (limit if x + y > limit else (-limit if x + y < -limit else x + y))',
    'coverage':'amount <= capacity * count or (amount > capacity * count and (amount - capacity * count) % capacity < capacity)'}
NAMES = dict(burst=['address','length','width'],roundeven=['numerator','divisor','reading'],
             saturate=['x','y','limit','reported'], coverage=feedback71.NAMES['coverage'],
             cycle=feedback71.NAMES['cycle'],clock=feedback71.NAMES['clock'])
CONTRACTS = {
    'burst':'A memory burst uses length consecutive bytes starting at address. Return True exactly if they all lie in one aligned block of width bytes. Blocks start at byte zero. Integer address 0..127, length 1..48, width 1..32.',
    'roundeven':'A converter divides numerator by divisor and rounds to the nearest integer. An exact halfway tie rounds to the EVEN neighbor. Return True exactly if reading is the correct rounded value. Integer numerator 0..95, divisor 1..16, reading 0..96.',
    'saturate':'A signed accumulator adds x and y, then clamps the sum to the inclusive interval from -limit-1 to limit. Return True exactly if reported is the clamped sum. Integers x, y, reported in -16..15 and limit in 1..15.',
    'coverage':feedback71.CONTRACTS['coverage'],
    'cycle':feedback71.CONTRACTS['cycle'],'clock':feedback71.CONTRACTS['clock']}
ORDER=['burst_failures','burst_balanced','roundeven_balanced','roundeven_failures',
       'saturate_failures','saturate_balanced','coverage_balanced','coverage_failures']
TOTALS=dict(burst=(196608,190464),roundeven=(148992,139680),saturate=(491520,458752),
            coverage=(110939,110939),cycle=(278783,278783))
BOUNDS=dict(burst=[(0,127),(1,48),(1,32)],roundeven=[(0,95),(1,16),(0,96)],
            saturate=[(-16,15),(-16,15),(1,15),(-16,15)],
            coverage=[(0,2**53-1),(1,2**31-1),(0,2**53)])
POOL=dict(burst=(2,13),roundeven=(1,6),saturate=(2,7),coverage=(1,41))
RULES=feedback71.RULES.replace('literals 0 and 1','literals 0, 1 and 2')


def tree(domain,raw,*,names=None):
    names=NAMES if names is None else names
    require(domain in names and type(raw) is str and 0<len(raw)<=512 and '#' not in raw
            and all(32<=ord(c)<=126 for c in raw),'one bounded ASCII expression required')
    root=ast.parse(raw,mode='eval').body
    nodes=list(ast.walk(root))
    require(len(nodes)<=128 and all(type(n) in lang.NODES for n in nodes),'unsupported grammar')
    for n in nodes:
        if isinstance(n,ast.Name):
            require(n.id in names[domain],'unexpected input')
        if isinstance(n,ast.Constant):
            require(type(n.value) in (int,bool) and n.value in (0,1,2),'invalid literal')
    return root


def valid_args(domain,args):
    require(domain in NAMES and len(args)==len(NAMES[domain]) and
            all(type(n) is int for n in args),'wrong signature')
    if domain in ('cycle','clock'):
        require(2<=args[-1]<=32 and all(0<=n<args[-1] for n in args[:-1]),'position out of range')
    else:
        require(all(lo<=n<=hi for n,(lo,hi) in zip(args,BOUNDS[domain])),'out of domain')


def observe(domain,source,args):
    valid_args(domain,args)
    root=tree(domain,source)
    # Only the closed arithmetic tree reaches this point. No user functions,
    # calls, strings or attributes are allowed. Bindings are bounded plain ints.
    code=compile(ast.Expression(root),'<verified grammar>','eval')
    result=eval(code,{'__builtins__':{}},dict(zip(NAMES[domain],args)))
    require(type(result) is bool,'expected boolean')
    return result


def lesson(role,pool):
    require(role in ORDER,'unknown assignment')
    domain,policy=role.split('_')
    original=SEEDS[domain]
    require(set(pool)=={'old_sha256','failures','preserve'} and
            pool['old_sha256']==lang.fingerprint(original),'source mismatch')
    seen=set()
    for key,count in [('failures',6),('preserve',3)]:
        require(type(pool[key]) is list and len(pool[key])==count,'feedback size')
        for row in pool[key]:
            require(type(row) is list and len(row)==len(NAMES[domain])+2,'invalid example')
            *args,old,want=row
            require(type(want) is bool and observe(domain,original,args) is old
                    and (old is want)==(key=='preserve'),'mislabeled example')
            i,n=POOL[domain]
            require(args[i]==n and tuple(args) not in seen,'private or duplicate case')
            seen.add(tuple(args))
    rows=pool['failures'] if policy=='failures' else pool['failures'][:3]+pool['preserve']
    return dict(role=role,old_sha256=pool['old_sha256'],rows=rows)


def payload(role,pool):
    data=lesson(role,pool)
    domain=role.split('_')[0]
    columns=NAMES[domain]+['current','required']
    user=(CONTRACTS[domain]+'\nRepair the following rejected expression. Correct every incorrect '
          'result and preserve every correct result.\n'+SEEDS[domain]+'\nExamples in order ['+
          ', '.join(columns)+']:\n'+json.dumps(data['rows'],separators=(',',':'))+'\n'+RULES)
    return providers._chat_payload(CONFIG,'You are a Python engineer repairing a Boolean diagnostic.',
                                   user,feedback71.SCHEMA)


def measure(domain,raw,rows):
    hits=errors=0
    for row in rows:
        try:
            hits+=int(observe(domain,raw,row[:-2]) is row[-1])
        except (ValueError,ArithmeticError):
            errors+=1
    return dict(total=len(rows),passed=hits,errors=errors)


def routine(domain,raw):
    return 'def test_value('+', '.join(NAMES[domain])+'):\n    return '+ast.unparse(tree(domain,raw))+'\n'


def manifest(domain,pool):
    # The two queue jobs use the same complete set of public examples. Only the
    # selected six enter either prompt. Independent tests run before submission.
    rows=pool['failures']+pool['preserve']
    cases=[(tuple(r[:-2]),r[-1]) for r in rows]
    extra={
        'burst':[((0,1,1),True),((11,2,12),False),((127,1,32),True)],
        'roundeven':[((5,2,2),True),((7,2,4),True),((9,2,5),False)],
        'saturate':[((-16,-16,15,-16),True),((15,15,1,1),True),((-2,-3,4,-4),False)],
        'coverage':[((0,7,0),True),((7,4,1),False),((14,7,3),False)]}
    job=dict(brief=CONTRACTS[domain],instructions=RULES,needs=[],files={domain+'.py':routine(domain,SEEDS[domain])},
             public={'test_public.py':feedback71.suite(domain,cases)},
             private={'test_extra.py':feedback71.suite(domain,extra[domain])})
    return dict(jobs={domain:job},final={'test_final.py':feedback71.suite(domain,cases+extra[domain])})


def decision(domain,old,new,grade,*,totals=None):
    """Reject a single lost check even if the overall count improved."""
    totals=TOTALS if totals is None else totals
    fields={'total','passed','gained','lost','retained','still_failed','errors'}
    require(domain in totals and set(grade)==fields|{'source_sha256','old_sha256','status','heldout'}
            and grade['source_sha256']==lang.fingerprint(new)
            and grade['old_sha256']==lang.fingerprint(old),'wrong evidence binding')
    hidden=grade['heldout']
    require(type(hidden) is dict and set(hidden)==fields,'incomplete holdout')
    for row,total in zip((grade,hidden),totals[domain]):
        require(all(type(row[k]) is int and 0<=row[k]<=grade[k] for k in fields)
                and row['total']==total==row['gained']+row['lost']+row['still_failed']+row['retained']
                and row['passed']==row['retained']+row['gained']
                and row['errors']<=row['lost']+row['still_failed'],'inconsistent counts')
    require(grade['status']==('PASS' if grade['passed']==grade['total'] else 'FAIL'),'wrong status')
    if grade['lost']:
        return 'REGRESSION'
    if grade['errors']:
        return 'INVALID_RESULT'
    if grade['still_failed']:
        return 'INCOMPLETE'
    return 'PASS'
