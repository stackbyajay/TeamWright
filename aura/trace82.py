"""Public evidence for the PCM16 diagnosis task. No execution of model expressions."""
import ast
import hashlib
from pathlib import Path
import re

from . import pcm_trace80, predict81
from .engineering import digest, require

CONSENT = 'Measure verified PCM helpers with the original scanner. Require an independent trace and causal rule before repair.'
NAMES = ('i', 'channels', 'channel')
TARGET = {(1, 1, 0): 1, (0, 0, 1): 1}


def _polynomial(node):
    """Canonical sparse coefficients for three independent integer variables."""
    if isinstance(node, ast.Name) and node.id in NAMES:
        return {tuple(int(x == node.id) for x in NAMES): 1}
    if isinstance(node, ast.Constant) and type(node.value) is int and 0 <= node.value <= 32:
        return {(0, 0, 0): node.value} if node.value else {}
    require(isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)),
            'expected integer arithmetic')
    left, right = _polynomial(node.left), _polynomial(node.right)
    if isinstance(node.op, ast.Mult):
        result = {}
        for a, x in left.items():
            for b, y in right.items():
                key = tuple(m+n for m,n in zip(a,b))
                result[key] = result.get(key,0) + x*y
    else:
        result = left.copy()
        sign = -1 if isinstance(node.op, ast.Sub) else 1
        for key, val in right.items():
            result[key] = result.get(key,0) + sign*val
    return {key: val for key,val in result.items() if val}


def rule_matches(expr):
    """Recognize equivalent polynomial rules, including commuted operands."""
    if type(expr) is not str or not 0 < len(expr) <= 96 or not re.fullmatch(r'[a-z0-9 +*()-]+', expr):
        return False
    # Reject nondecimal literals even when Python would convert them to small integers.
    if re.search(r'0[box]', expr):
        return False
    try:
        tree = ast.parse(expr.strip(), mode='eval')
        return len(list(ast.walk(tree))) <= 25 and _polynomial(tree.body) == TARGET
    except (ValueError, SyntaxError, RecursionError):
        return False


def original(obj):
    require(type(obj) is dict and set(obj) == set(predict81.FIELDS) | {'prediction','rule'}
            and type(obj['rule']) is str, 'missing causal response')
    return {k:v for k,v in obj.items() if k!='rule'}


def assess(obj):
    base = predict81.assess(original(obj))
    wrong = set(base['mismatches'])
    feedback = [base['feedback']] if base['feedback'] else []
    if not rule_matches(obj['rule']):
        wrong.add('rule')
        feedback.append('Write the original append arithmetic in i, channels and channel. Use only +, - and *.')
    elif 'cause' in wrong:
        feedback.append('The arithmetic agrees with the code. Choose the mechanism that describes its units.')
    elif 'prediction' in wrong:
        feedback.append('Evaluate your rule separately on each event. Keep the actual output distinct from the required frame.')
    if obj['block']>=len(obj['prediction']) or not obj['prediction'][obj['block']] or (
            obj['prediction'][obj['block']][0]!=obj['local']):
        wrong.add('local_prediction')
        feedback.append('The first prediction for the reported channel must agree with local.')
    return dict(base, status='REJECT' if wrong else 'CONSISTENT', mismatches=sorted(wrong),
                feedback=' '.join(feedback), answer_id=digest(obj))


def decide(first, second=None):
    old = assess(first)
    if second is None:
        return 'INDEPENDENT_REVIEW' if old['status']=='CONSISTENT' else 'PUBLIC_CORRECTION'
    require(old['status']=='REJECT','unearned second turn')
    new = assess(second)
    if old['answer_id']==new['answer_id']:
        return 'ESCALATE_NO_PROGRESS'
    if (set(new['mismatches']) - set(old['mismatches']) or
            predict81.preserved(first['prediction']) - predict81.preserved(second['prediction'])):
        return 'ESCALATE_REGRESSION'
    return 'INDEPENDENT_REVIEW' if new['status']=='CONSISTENT' else 'ESCALATE_EXHAUSTED'


def make_events(frames, observed, required):
    events = []
    for ch, (hits,row,wanted) in enumerate(zip(frames,observed,required,strict=True)):
        for i,y,target in zip(hits,row,wanted,strict=True):
            events.append(dict(channel=ch,frame=i,actual=y,required=target))
    return events


def hashes(sources):
    return {name:hashlib.sha256(body.encode()).hexdigest() for name,body in sources.items()}


def validate(trace, deps, faulty):
    """Rebuild the frozen public observation without running code during replay."""
    samples = predict81.SAMPLES
    frames = pcm_trace80.rail_positions(samples,2)
    sources = {'channel_samples.py':deps['a']['channel_samples.py'],
               'rail_frames.py':deps['b']['rail_frames.py'], 'scan_rails.py':faulty}
    expected = dict(version=2,source_sha256=hashes(sources),samples=samples,channels=2,
                    signals=[samples[::2],samples[1::2]],frames=frames,observed=predict81.MEASURED,
                    events=make_events(frames,predict81.MEASURED,frames))
    require(digest(trace)==digest(expected),'changed PCM measurement or dependency')


def load(home, deps, faulty, receipt, *, create=False):
    from .dialogue import read
    path = Path(home)/'trace.json'
    check = Path(home)/'checks/trace.json'
    require(not path.is_symlink() and not check.is_symlink(),'linked measurement')
    trace, proof = read(path), read(check)
    validate(trace,deps,faulty)
    require(proof==dict(status='PASS',role='trace',trace_sha256=hashlib.sha256(path.read_bytes()).hexdigest()),
            'unverified PCM measurement')
    linkage = dict(trace_id=digest(trace), trace_check=digest(proof))
    if create:
        receipt.update(linkage)
    require(all(receipt.get(k)==v for k,v in linkage.items()),'changed trace receipt')
    return trace


def evidence(trace):
    """Render only public facts. Never forward unfiltered trace data to the model."""
    rows = ['channel | i (helper frame) | channels | actual appended value | required frame']
    for e in trace['events']:
        actual = e['actual'] if e['channel']==0 else '?'
        rows.append(f"{e['channel']} | {e['frame']} | {trace['channels']} | {actual} | {e['required']}")
    return (
        'Trace the existing code before repairing it. Fill in the actual values marked ?.\n'
        f"Measured PCM16 input {trace['samples']}. Each row is one hit.\n" + '\n'.join(rows) +
        '\nrule = copy the arithmetic inside the original append comprehension using i, channels and channel. '
        'Use only +, - and * with optional parentheses.\n'
        'prediction = group the actual appended numbers by channel, including the measured [2] for channel 0. '
        'Compute each ? by applying rule to its row.\n'
        'cause = choose what the arithmetic does. A skips the first frame, B swaps channels, '
        'C converts frame numbers to interleaved sample offsets, D changes the sample rate.\n'
        'For the first mismatch, block = channel, local = actual appended value, expected = required frame.\n'
        'probe = required zero-based frame of the rail on channel 1 in the separate stereo frames [[0,1],[2,-32768]].')
