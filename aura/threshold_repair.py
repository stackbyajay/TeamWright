"""An offline worker for boundary mistakes in small threshold functions."""
import ast
import json
import operator
from pathlib import Path
from tempfile import TemporaryDirectory

from . import trial_sandbox
from .engineering import require, unique_object

_RULES = {
    ast.Lt: ('<', '<=', operator.lt), ast.LtE: ('<=', '<', operator.le),
    ast.Gt: ('>', '>=', operator.gt), ast.GtE: ('>=', '>', operator.ge),
}

_RUN = """
import core, json, sys
def measure(value):
    lines = set()
    def capture(frame, event, arg):
        if frame.f_code is core.build.__code__:
            if event == 'line':
                lines.add(frame.f_lineno)
            return capture
    sys.settrace(capture)
    try:
        answer = core.build(value)
    finally:
        sys.settrace(None)
    if type(answer) is not bool:
        raise ValueError()
    return dict(actual=answer, lines=sorted(lines))
with open('inputs.json') as f:
    print(json.dumps({k: measure(v) for k, v in json.load(f).items()}))
"""


def observe(files, inputs):
    """Execute only the provided core module, in a fresh offline sandbox."""
    require(set(files) == {'core.py'}, 'expected only core.py')
    _, _, _, _, predict = _predicate(files['core.py'])
    for data in inputs.values():
        predict(data)
    data = json.dumps(inputs, allow_nan=False).encode()
    require(len(data) <= 65536, 'oversized probe packet')
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / 'core.py').write_bytes(files['core.py'].encode())
        (root / 'inputs.json').write_bytes(data)
        status, out, err = trial_sandbox.run(root, ['-c', _RUN])
    require(status == 0 and not err, 'incomplete isolated measurement')
    result = json.loads(out, object_pairs_hook=unique_object)
    require(type(result) is dict and result.keys() == inputs.keys()
            and all(type(item) is dict and type(item.get('actual')) is bool
                    for item in result.values()), 'expected all boolean outcomes')
    return result


def _predicate(source):
    tree = ast.parse(source)
    require(len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef), 'one function required')
    fn = tree.body[0]
    args = fn.args
    require(fn.name == 'build' and not fn.decorator_list and len(args.args) == 1
            and not (args.posonlyargs or args.defaults or args.vararg or args.kwarg or args.kwonlyargs)
            and fn.returns is None and args.args[0].annotation is None
            and not getattr(fn, 'type_params', ())
            and len(fn.body) == 1 and isinstance(fn.body[0], ast.Return), 'unsupported function')
    expr = fn.body[0].value
    require(isinstance(expr, ast.Compare) and len(expr.ops) == 1 and type(expr.ops[0]) in _RULES
            and expr.lineno == expr.end_lineno, 'expected a single comparison')
    left, right = expr.left, expr.comparators[0]
    old, new, compare = _RULES[type(expr.ops[0])]
    line = source.split('\n')[expr.lineno - 1].encode()
    gap = line[left.end_col_offset:right.col_offset]
    require(gap.strip() == old.encode(), 'ambiguous operator position')
    column = left.end_col_offset + gap.index(old.encode())

    def value(node, data):
        if isinstance(node, ast.Constant):
            result = node.value
        else:
            require(isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name)
                    and node.value.id == args.args[0].arg and isinstance(node.slice, ast.Constant)
                    and type(node.slice.value) is str and type(data) is dict
                    and node.slice.value in data, 'unsupported operand')
            result = data[node.slice.value]
        require(type(result) is int, 'expected integer operands')
        return result

    operands = [node for node in (left, right) if isinstance(node, ast.Subscript)]
    require(operands and all(isinstance(node.slice, ast.Constant) and
                             type(node.slice.value) is str for node in operands),
            'expected named integer inputs')
    fields = {node.slice.value for node in operands}

    def predict(data):
        require(type(data) is dict and set(data) == fields, 'unexpected threshold fields')
        a, b = value(left, data), value(right, data)
        return compare(a, b), a == b

    return expr.lineno, column, old, new, predict


def diagnose(request):
    """Model a restricted predicate statically. Never run the challenge here."""
    source = request['source']
    line, _, old, new, predict = _predicate(source)
    seen = set()
    for key, case in request['public'].items():
        actual, equal = predict(case['input'])
        expected = case['expected']
        require(type(expected) is bool and actual is request['measurements'][key]['actual']
                and (actual != expected) == equal, 'inconsistent boundary explanation')
        seen.add(equal)
    forecast, equal = predict(request['probe'])
    require(seen == {True, False} and equal, 'need a boundary probe and a non-boundary control')
    control = 'A strictly unequal pair must retain its original classification.'
    if request.get('hint'):
        control += ' Recheck the reviewed lesson: ' + request['hint']
    return dict(line=line, operation=source.split('\n')[line - 1], forecast=forecast,
                cause=f'At equality {old} returns {forecast}. The public contract needs {new}.',
                control=control)


def repair(request):
    """Change just the predicted comparison. Preserve comments and UTF-8 bytes."""
    rows = request['source'].split('\n')
    line, column, old, new, _ = _predicate(request['source'])
    require(request['diagnosis'] == diagnose(request), 'inconsistent diagnosis')
    raw = rows[line - 1].encode()
    rows[line - 1] = (raw[:column] + new.encode() + raw[column + len(old):]).decode()
    return '\n'.join(rows)
