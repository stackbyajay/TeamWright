"""Carry a verified period rule from one diagnosis to a paired repair comparison."""
import json
import random

from . import diagnosis65, period_rule67 as calc, providers, trace66, trace67
from .engineering import digest, require

CASES = ('m', 'n')
ORDER = ('m-slot', 'm-free', 'n-free', 'n-slot')
INPUTS = {
    'm': ([[8, 3, 1, -8, 2, 0, 1, -3, 1, 2, 0, -4, 1, -9, 0, 0, 1, 9], 5, 8],
          [[2, 0, -10, 1, -1, 4, 3, -2, 0, 1, 7, -9, -4, 3, -8], 4, 7]),
    'n': ([[0, 1, -7, 1, 2, -4, 1, 5, -9, 3, 1, 7, 0, 8, -2], 4, 7],
          [[9, 1, 0, 2, -3, 2, 7, 1, 2, 0, -9, 1, -3, 0], 5, 7])}
BUG = {'m': 'i * width + 2 * local', 'n': 'local'}
CAUSE = {'m': 'double_local', 'n': 'omit_start'}
DEFINITIONS = {
    'double_local': 'adds the within-period hit offset twice to the period start',
    'omit_start': 'returns the within-period hit offset alone, omitting the period start',
    'subtract_local': 'subtracts the within-period hit offset from the period start',
    'double_start': 'adds the period start twice to the within-period hit offset'}
BOUNDARY = dict(clean=-1, first_hit=0, partial='keep', indexing='zero-based')
SLOT = dict(type='object', required=['rule'], additionalProperties=False,
            properties=dict(rule=dict(type='string')))


def broken(key):
    return trace66.broken('p').replace(trace66.FAULTS['p'], BUG[key])


def make_plan(helpers):
    scope = trace67.helpers_for(helpers)
    randomizer = random.Random(68)
    cases = {}
    for key in CASES:
        source = broken(key)
        # Only the built-in fault fixtures run here. Model code is graded in isolation.
        exec(source, scope)
        main, probe = INPUTS[key]
        samples, width, limit = main
        observed = scope['clip_positions'](*main)
        rows = []
        for i, block in enumerate(scope['periods'](samples, width)):
            local = scope['first_clip'](block, limit)
            start = i * width
            want = next((k for k in range(start, min(start + width, len(samples)))
                         if abs(samples[k]) >= limit), -1)
            require(want == (-1 if local < 0 else start + local), 'helper disagreement')
            rows.append(dict(block=i, start=start, local=local, observed=observed[i], required=want))
        require(sum(r['observed'] != r['required'] for r in rows) >= 2, 'weak failure fixture')
        options = randomizer.sample(list(DEFINITIONS), len(DEFINITIONS))
        cases[key] = dict(main=main, probe=probe, broken=source, trace=rows, options=options)
    return dict(version='0.6.8', diagnoses=list(CASES), order=list(ORDER), seed=68,
                profile=trace66.CONFIG.copy(), attempts=1, context=4096, max_calls=6,
                helpers=helpers, definitions=DEFINITIONS.copy(), boundary=BOUNDARY.copy(), cases=cases)


def truth(key, case):
    row = next(r for r in case['trace'] if r['observed'] != r['required'])
    samples, width, limit = case['probe']
    start = (len(samples)-1) // width * width
    probe = next(k for k in range(start, len(samples)) if abs(samples[k]) >= limit)
    return dict(cause='ABCD'[case['options'].index(CAUSE[key])], block=row['block'],
                local=row['local'], expected=row['required'], probe=probe)


def decide(plan, key, raw):
    """Score rule and meaning independently. Derive positions without reading the required column."""
    case = plan['cases'][key]
    require(type(raw) is dict and set(raw) == {'cause', 'rule'}
            and raw['cause'] in case['options'], 'wrong diagnosis format')
    tape = calc.parse(raw['rule'])
    helpers = trace67.helpers_for(plan['helpers'])
    predictions = calc.apply(tape, case['main'], case['probe'],
                             [r['observed'] for r in case['trace']],
                             helpers['periods'], helpers['first_clip'])
    result = dict(raw=raw, equivalent=calc.consistent(tape), positions_by='calculator')
    if predictions is None:
        return dict(result, status='FAIL', wrong=['no_divergence'])
    answer = dict(cause='ABCD'[case['options'].index(raw['cause'])], **predictions)
    expected = truth(key, case)
    wrong = sorted(k for k in expected if answer[k] != expected[k])
    if not result['equivalent']:
        wrong.append('rule')
    if not wrong:
        diagnosis65.validate(diagnosis65.PREFIX + json.dumps(answer), digest(expected))
    return dict(result, answer=answer, status='FAIL' if wrong else 'PASS', wrong=wrong)


def transfer(plan, key, decision, receipt):
    """Bind the exact report to its case, diagnosis reply and two intended recipients."""
    require(key in CASES and decision.get('status') == 'PASS', 'unverified cause')
    require(digest(decision) == digest(decide(plan, key, decision['raw'])), 'unverified diagnosis')
    require(type(receipt) is dict and set(receipt) == {'request', 'reply', 'meter'} and
            all(type(v) is str and len(v) == 64 and set(v) <= set('0123456789abcdef')
                for v in receipt.values()), 'missing diagnosis receipt')
    return dict(version=plan['version'], plan=digest(plan), case=key,
                destinations=[s for s in ORDER if s.startswith(key + '-')],
                receipt=receipt.copy(), diagnosis=decision['answer'].copy(),
                cause=decision['raw']['cause'], rule=decision['raw']['rule'],
                boundary=BOUNDARY.copy())


def checked(plan, lane, handoff):
    """Validate content only. The collector independently rebuilds receipts before use."""
    require(lane in ORDER and type(handoff) is dict, 'unexpected recipient')
    key = lane.split('-')[0]
    raw = {k: handoff.get(k) for k in ['rule', 'cause']}
    expected = transfer(plan, key, decide(plan, key, raw), handoff.get('receipt', {}))
    require(digest(expected) == digest(handoff), 'handoff differs')
    return expected


def materialize(plan, lane, handoff, submission):
    """Produce candidate bytes only. No model code runs here."""
    approved = checked(plan, lane, handoff)
    key = approved['case']
    source = plan['cases'][key]['broken']
    require(source == broken(key), 'unrecognized faulty source')
    return assemble(source, BUG[key], lane, approved, submission)


def assemble(source, expression, lane, approved, submission):
    """Apply an edit after the calling workflow verifies the handoff and target."""
    require(type(submission) is dict, 'expected a single edit')
    if lane.endswith('-free'):
        require(set(submission) == {'clip_positions.py'}, 'wrong file')
        source = submission['clip_positions.py']
        require(type(source) is str and 0 < len(source.encode()) <= 8192, 'invalid module size')
        return source
    require(set(submission) == {'rule'}, 'only the hit expression may change')
    rule = submission['rule']
    require(calc.parse(rule) == calc.parse(approved['rule']), 'verified expression changed')
    # The grammar permits no other identifier containing "size".
    replacement = '(' + rule.strip().replace('size', 'len(block)') + ')'
    target = 'else ' + expression + ')\n'
    require(source.count(target) == 1, 'stale expression target')
    return source.replace(target, 'else ' + replacement + ')\n')


def payload(plan, lane, handoff=None):
    require(lane in (CASES if handoff is None else ORDER), 'wrong task')
    case = plan['cases'][lane[0]]
    text = brief(plan, case)
    if handoff is None:
        system = 'Diagnose the faulty position calculation. Return only the requested JSON object.'
        options = case['options']
        text += ('Measured period rows (observed is faulty, required is correct):\n'
                 + trace66.render(case['trace'], 'rows') + '\nSecond recording (samples,width,limit): '
                 + json.dumps(case['probe']) + '\nPossible faults:\n'
                 + ''.join(f"{k} = {DEFINITIONS[k]}\n" for k in options)
                 + 'Return cause (the name describing what the faulty code does) and rule (the corrected '
                   'absolute index expression when local >= 0). A calculator will apply your rule to both '
                   'recordings. Use only i (period number), width, size (length of block), local (hit '
                   'within block), 0, 1, +, -, *, parentheses. Degree at most two. At most 15 operands '
                   'and binary operations combined, 96 ASCII characters. Expression only.')
        schema = dict(type='object', required=['cause', 'rule'], additionalProperties=False,
                      properties=dict(cause=dict(type='string', enum=options), rule=dict(type='string')))
    else:
        item = checked(plan, lane, handoff)
        return repair_payload(plan, lane, item)
    return providers._chat_payload(plan['profile'], system, text, schema)


def brief(plan, case):
    return ('Report the first sample with abs(value) >= limit in each period. Use its absolute '
            'zero-based index in the recording or -1 for a clean period. A period starts at '
            'its number times width. Keep the short final period.\nVerified helpers (read only):\n'
            + ''.join(plan['helpers'][n] for n in trace66.PINS)
            + 'Faulty code:\n' + case['broken'] + 'Main (samples,width,limit): '
            + json.dumps(case['main']) + '\n')


def repair_payload(plan, lane, item):
    text = brief(plan, plan['cases'][lane[0]])
    system = 'Repair clip_positions using the verified diagnosis. Return only the requested JSON object.'
    text += ('Verified fault: ' + DEFINITIONS[item['cause']] + '.\nVerified diagnosis: '
             + json.dumps(item['diagnosis'], sort_keys=True) + '\n'
             + 'Verified correction when local >= 0: ' + item['rule'] + '\n'
             + 'i is the zero-based period number. size means len(block). local is first_clip(block, limit). '
               'Keep -1 unchanged when local == -1. A local hit of 0 is valid and must return the '
               'start of the period. Call periods exactly once even on empty input and first_clip '
               'exactly once per period in order. Use both results. Preserve inputs. Return a list of integers.\n')
    if lane.endswith('-slot'):
        text += ('Return only the verified correction expression as rule, preserving its operands and '
                 'operations. The system replaces just the nonnegative hit expression in the faulty function.')
        schema = SLOT
    else:
        text += ('Return the entire corrected Python function under clip_positions.py. Keep the signature. '
                 'No imports, annotations, test code or helper definitions.')
        schema = trace66.REPAIR
    return providers._chat_payload(plan['profile'], system, text, schema)
