"""Fresh repair-only study. Diagnostic tools see observations, never the answer key."""
from random import Random
from . import trace66, trace67, handoff68

ORDER = ('r-slot', 'r-free', 's-free', 's-slot')
INPUTS = {
    'r': ([[1, 2, 3, 4, -7, 1, -9, 3, 0, -6, 8, 0, -8, 1], 4, 7],
          [[0, -8, 1, 9, 0, -6, 1, -4, 5, 3, 0, 0, 8, 3, 5, -9, 7], 5, 8]),
    's': ([[0, 2, -3, 7, 8, 2, -9, 0, 1, 2, 1, 1, 1, -9], 4, 7],
          [[1, 0, -1, 8, 7, 1, 0, -5, -6, 0, 7, 3, 5, -9], 3, 7])}
FAULTS = {'r': '2 * i * width + local', 's': 'i * width - local'}
RULE = 'i * width + local'


def faulty(key):
    return trace66.broken('p').replace(trace66.FAULTS['p'], FAULTS[key])


def make_plan(helpers):
    scope = trace67.helpers_for(helpers)
    cases = {}
    randomizer = Random(69)
    for key,(main, probe) in INPUTS.items():
        source = faulty(key)
        # Only these two fixed built-in faults and the two pinned historical helpers.
        exec(source, scope)
        samples, width, limit = main
        observed = scope['clip_positions'](*main)
        trace = []
        for i, block in enumerate(scope['periods'](samples,width)):
            hit = scope['first_clip'](block, limit)
            start = i * width
            trace.append(dict(block=i, start=start, local=hit, observed=observed[i],
                              required=-1 if hit < 0 else start + hit))
        cases[key] = dict(main=main, probe=probe, broken=source, trace=trace,
                          probe_observed=scope['clip_positions'](*probe),
                          options=randomizer.sample(list(handoff68.DEFINITIONS), 4))
    return dict(version='0.6.9', order=list(ORDER), seed=69, profile=trace66.CONFIG.copy(),
                attempts=1, context=4096, max_calls=4, helpers=helpers,
                definitions=handoff68.DEFINITIONS.copy(), boundary=handoff68.BOUNDARY.copy(),
                rule=RULE, cases=cases)


def diagnose(plan, key):
    from .diagnostics69 import observations, select
    from .engineering import require
    from . import period_rule67 as calc
    case = plan['cases'][key]
    scope = trace67.helpers_for(plan['helpers'])
    reports = []
    for mode in ('main','probe'):
        samples,width,limit = case[mode]
        local = [scope['first_clip'](b,limit) for b in scope['periods'](samples,width)]
        actual = [r['observed'] for r in case['trace']] if mode=='main' else case['probe_observed']
        reports.append(observations(width,local,actual))
    route = select(reports[0], followup=lambda:reports[1])
    require(route['status']=='MATCH' and route['origin']=='built-in','unknown or ambiguous cause')
    name = route['tool']
    from .cause68 import discriminate
    require(all(name in discriminate(r['width'],r['hits'],r['actual'])['matches']
                for r in reports), 'inconsistent explanation')
    tape = calc.parse(plan['rule'])
    require(calc.consistent(tape), 'invalid correction')
    values = calc.apply(tape,case['main'],case['probe'],reports[0]['actual'],
                        scope['periods'],scope['first_clip'])
    require(values is not None, 'failure not reproduced')
    answer = dict(cause='ABCD'[case['options'].index(name)],**values)
    return dict(status='PASS', cause=name, answer=answer, route=route,
                rule=plan['rule'], positions_by='calculator')


def transfer(plan, key, decision, release_sha):
    from .engineering import digest, require
    require(digest(decision)==digest(diagnose(plan,key)), 'changed diagnosis')
    return dict(version=plan['version'], case=key, plan=digest(plan), decision=digest(decision),
                release=release_sha, destinations=[x for x in ORDER if x[0]==key],
                diagnosis=decision['answer'], cause=decision['cause'], rule=decision['rule'],
                boundary=plan['boundary'])


def checked(plan, lane, item):
    from .engineering import require, digest
    require(lane in ORDER and type(item) is dict, 'wrong lane')
    key=lane[0]
    require(digest(item)==digest(transfer(plan,key,diagnose(plan,key),item['release'])),
            'changed handoff')
    return item


def payload(plan, lane, item):
    return handoff68.repair_payload(plan,lane,checked(plan,lane,item))


def materialize(plan,lane,handoff,submission):
    from .engineering import require
    source=plan['cases'][lane[0]]['broken']
    require(source==faulty(lane[0]), 'changed target')
    return handoff68.assemble(source,FAULTS[lane[0]],lane,checked(plan,lane,handoff),submission)

CASES = tuple(INPUTS)
