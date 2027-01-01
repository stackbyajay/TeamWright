"""Fit one small arithmetic edit to literal public assertions and peer feedback."""
import ast
import json
import operator
import sys


OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.FloorDiv: operator.floordiv}


def evaluate(node, inputs):
    if isinstance(node, ast.Constant) and type(node.value) is int:
        return node.value
    if isinstance(node, ast.Name):
        return inputs[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in OPS:
        return OPS[type(node.op)](evaluate(node.left, inputs), evaluate(node.right, inputs))
    raise ValueError("unsupported return arithmetic")


def candidates(expr):
    # A numerator biased by denominator - 1 suggests alternative rounding modes.
    if (isinstance(expr.op, ast.FloorDiv) and isinstance(expr.left, ast.BinOp)
            and isinstance(expr.left.op, ast.Add) and isinstance(expr.left.right, ast.BinOp)
            and isinstance(expr.left.right.op, ast.Sub)):
        value = expr.left.left
        half = ast.BinOp(expr.right, ast.FloorDiv(), ast.Constant(2))
        yield ast.BinOp(ast.BinOp(value, ast.Add(), half), expr.op, expr.right)
        yield ast.BinOp(value, expr.op, expr.right)
    for op in OPS:
        if not isinstance(expr.op, op):
            yield ast.BinOp(expr.left, op(), expr.right)


def examples(packet, name):
    for text in packet['public_tests'].values():
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, ast.Call) and ast.unparse(node.func) == 'self.assertEqual':
                call, expected = node.args
                if ast.unparse(call.func) == name:
                    yield tuple(map(ast.literal_eval, call.args)), ast.literal_eval(expected)
    for line in packet['brief'].splitlines():
        if line.startswith('Prior attempt: Counterexample '):
            check = ast.parse(line.split('Counterexample ', 1)[1], mode='eval').body
            if (isinstance(check, ast.Compare) and len(check.ops) == 1
                    and isinstance(check.ops[0], ast.Eq) and ast.unparse(check.left.func) == name):
                yield tuple(map(ast.literal_eval, check.left.args)), ast.literal_eval(check.comparators[0])


def propose(packet):
    (filename, source), = packet['files'].items()
    function = ast.parse(source).body[-1]
    params = [a.arg for a in function.args.args]
    cases = list(examples(packet, function.name))
    if not cases:
        raise ValueError("missing public examples")
    for expr in candidates(function.body[-1].value):
        try:
            if all(evaluate(expr, dict(zip(params, args, strict=True))) == expected
                   for args, expected in cases):
                prefix, marker, _ = source.rpartition('    return ')
                if marker:
                    return {filename: prefix + marker + ast.unparse(expr) + '\n'}
        except ZeroDivisionError:
            continue
    raise ValueError("no single supported edit fits the examples")


if __name__ == '__main__':
    packet = json.load(sys.stdin)['packet']
    print(json.dumps(dict(ticket=packet['ticket'], files=propose(packet))))
