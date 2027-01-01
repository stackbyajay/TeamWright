"""Audio benchmark. Freeze version, public context, prompts and rubric before inference.

Each true check earns two points. Treat unattempted tasks separately. For the
four JSON tasks a malformed object, extra key or duplicate key earns zero.
Missing fields lose their own checks. Preserve the original reply for review.
"""
import ast
import json
import operator
import re

from .engineering import unique_object


VERSION = 'audio-1'
CONTEXT = 'Our audio ring uses eight slots. The first slot is 0. Indexes increase by one.'
TASKS = {
    'debug': (
        'Python computes the next slot with i + 1 % 8. Fix it for every slot and repeated laps. '
        'Return only a JSON object with two strings. "expression" is a Python expression of at '
        'most 80 characters using only i, decimal integers, spaces, parentheses, +, -, %, &. '
        'For "reason" choose the cause of the bug from "rounding", "precedence", "mutation".'),
    'design': (
        'Design a nonblocking handoff from one producer to one audio callback. Each slot has '
        'an atomic ready flag, initially false. Only the producer sets it and only the callback '
        'clears it. Preserve unread data. Return only a JSON object with these five keys. '
        'Choose one listed string per key. "publish" sets ready before or after writing '
        '("before"/"after"). "store" is the order for both flag updates ("release"/"relaxed"). '
        '"load" is the order for both flag checks ("relaxed"/"acquire"). '
        '"full" selects "overwrite" or "drop_new". "empty" selects "silence" or "wait".'),
    'learn': (
        'In our invented D4 stereo format, the tens digit is left + 4 and the ones digit '
        'is right + 4. For example 35 decodes to [-1,1]. Return only a JSON object. '
        'Decode 82, 40 and 17 into [left,right] integer arrays under keys "82", "40", "17". '
        'Encode [-2,3] and [1,-4] into integers under keys "a" and "b" respectively.'),
    'teach': (
        'Teach a beginner what an audio buffer underrun means. Use plain English in at most '
        '60 words. Explain when it happens, one cause, a concrete example of what someone '
        'might hear and one practical way to prevent it. Return just the explanation.'),
    'plan': (
        'Plan verification of a wrap fix. Steps are S stress test, R reproduce the bug, '
        'U unit test the fix, F apply the fix, I integration test. Reproduce before fixing. '
        'Run both U and I after fixing and finish both before stress. Release only if every '
        'post-fix test passes. Return only a JSON object with "order" (an array of all five '
        'single-letter labels once each) and "accept" (choose "unit", "any" or "all").'),
}

RUBRIC = {
    'debug': [
        'Advances slot 0 to 1.', 'Advances every slot from 1 through 6 correctly.',
        'Wraps 7 to 0.', 'Produces two complete correct laps from 0.',
        'Identifies operator precedence as the original defect.'],
    'design': [
        'Publishes after writing.', 'Uses release stores for both ownership transfers.',
        'Uses acquire loads for both checks.', 'Drops the new input on full.',
        'Outputs silence without waiting on empty.'],
    'learn': [
        '82 decodes to [4,-2].', '40 decodes to [0,-4].', '17 decodes to [-3,3].',
        'Encodes a as 27.', 'Encodes b as 50.'],
    'teach': [
        'Explains that playback needs audio before enough samples are ready.',
        'Names a plausible cause and connects it to delayed or insufficient supply.',
        'Illustrates a plausible audible effect such as a gap or click in playback.',
        'Gives a concrete preventive action that can improve supply or timing margin.',
        'Uses at most 60 whitespace-separated words of clear beginner prose without unexplained jargon.'],
    'plan': [
        'Reproduces before applying the fix.', 'Runs unit tests after the fix.',
        'Runs integration tests after the fix.', 'Stress follows both tests.',
        'Requires all post-fix tests to pass.'],
}


def _arithmetic(node, i):
    """Interpret only a tiny integer grammar. Never run model code."""
    if isinstance(node, ast.Name) and node.id == 'i':
        return i
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.UnaryOp):
        op = {ast.UAdd: operator.pos, ast.USub: operator.neg}[type(node.op)]
        return op(_arithmetic(node.operand, i))
    if isinstance(node, ast.BinOp):
        op = {ast.Add: operator.add, ast.Sub: operator.sub,
              ast.Mod: operator.mod, ast.BitAnd: operator.and_}[type(node.op)]
        return op(_arithmetic(node.left, i), _arithmetic(node.right, i))
    raise ValueError('unsupported expression')


def _debug(expression):
    if not isinstance(expression, str) or not re.fullmatch(r'[i0-9 ()+%&-]{1,80}', expression):
        return [False] * 4
    try:
        tree = ast.parse(expression.strip(), mode='eval').body
    except (ValueError, SyntaxError):
        return [False] * 4
    outputs = []
    for i in range(8):
        try:
            outputs.append(_arithmetic(tree, i))
        except (ValueError, KeyError, ZeroDivisionError):
            outputs.append(None)
    slot = 0
    for expected in [1, 2, 3, 4, 5, 6, 7, 0] * 2:
        slot = outputs[slot]
        if slot != expected:
            break
    else:
        return [True] * 4
    return [outputs[0] == 1, outputs[1:7] == list(range(2, 8)), outputs[7] == 0, False]


def _invalid_number(value):
    raise ValueError('invalid JSON number')


def grade(task, reply):
    """Score raw text. Teach always requires independent reading against RUBRIC."""
    if task not in TASKS:
        raise ValueError('unknown audio task')
    if task == 'teach':
        return None
    zero = [False] * 5
    if not isinstance(reply, str) or len(reply) > 8192:
        return zero
    try:
        obj = json.loads(reply, object_pairs_hook=unique_object,
                         parse_constant=_invalid_number)
    except (ValueError, RecursionError):
        return zero
    if not isinstance(obj, dict):
        return zero
    if task == 'debug':
        if obj.keys() <= {'expression', 'reason'}:
            return _debug(obj.get('expression')) + [obj.get('reason') == 'precedence']
        return zero
    if task == 'plan':
        if not obj.keys() <= {'order', 'accept'}:
            return zero
        order = obj.get('order')
        checks = [False] * 4
        if (isinstance(order, list) and all(isinstance(s, str) for s in order)
                and len(set(order)) == len(order) and set(order) <= set('SRUFI')):
            def before(a, b):
                return a in order and b in order and order.index(a) < order.index(b)
            checks = [before('R', 'F'), before('F', 'U'), before('F', 'I'),
                      before('U', 'S') and before('I', 'S')]
        return checks + [obj.get('accept') == 'all']
    if task == 'design':
        key = dict(publish='after', store='release', load='acquire', full='drop_new', empty='silence')
    else:
        key = {'82': [4, -2], '40': [0, -4], '17': [-3, 3], 'a': 27, 'b': 50}
    if not obj.keys() <= key.keys():
        return zero
    # JSON booleans compare equal to 0 and 1 in Python.
    def matches(value, answer):
        if isinstance(answer, list):
            return value == answer and all(type(x) is int for x in value)
        return type(value) is type(answer) and value == answer

    return [matches(obj.get(field), answer) for field, answer in key.items()]
