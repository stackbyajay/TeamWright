"""Check scope, signatures, guards and integer-only expression structure."""
import ast
import json
import sys


def split(source):
    module = ast.parse(source)
    fn = module.body[-1]
    if not isinstance(fn, ast.FunctionDef) or not isinstance(fn.body[-1], ast.Return):
        raise ValueError("expected a function ending in a return")
    expr = fn.body.pop().value
    return ast.dump(module), {a.arg for a in fn.args.args}, expr


def inspect(packet):
    if packet['original'].keys() != packet['files'].keys():
        return 'Only assigned modules may be changed.'
    for name, source in packet['files'].items():
        original, names, before = split(packet['original'][name])
        current, _, expr = split(source)
        if current != original or ast.dump(before) == ast.dump(expr):
            return f'{name} needs a change confined to the return expression.'
        nodes = list(ast.walk(expr))
        allowed = (ast.Name, ast.Load, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.FloorDiv, ast.Constant)
        if len(nodes) > 48 or any(not isinstance(node, allowed) for node in nodes):
            return f'{name} requires bounded integer arithmetic with no new function calls.'
        if any(type(node.value) is not int for node in nodes if isinstance(node, ast.Constant)):
            return f'{name} has a non-integer constant.'
        used = {node.id for node in nodes if isinstance(node, ast.Name)}
        if names != used:
            return f'{name} must use each input and no external state.'
    return None


if __name__ == '__main__':
    packet = json.load(sys.stdin)['packet']
    reply = {key: packet[key] for key in ('request_id', 'task', 'reviewer', 'handle')}
    try:
        problem = inspect(packet)
    except (SyntaxError, ValueError, IndexError):
        problem = 'The submitted module does not retain the required function structure.'
    print(json.dumps(dict(**reply, decision='REQUEST_CHANGES' if problem else 'APPROVE',
                          note=problem or 'Only bounded integer expressions changed. Guards and signatures match.')))
