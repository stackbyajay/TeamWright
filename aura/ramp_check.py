"""Bounded offline checks for one operator-inspected gain-ramp function.

Only use verify() for a separately inspected and approved source in a trusted
Linux workspace. The grammar and process limits are not an OS sandbox.
"""
import ast
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from .engineering import require, unique_object
from .qualification import clearing
from . import ramp_oracle, ramp_trace


_MAX_BYTES = 8192
_MAX_NODES = 256
_CPU = 15
_WALL = 30
_MEMORY = 256 * 1024 * 1024
_FUNCTIONS = {'abs': abs, 'divmod': divmod, 'min': min, 'max': max}
_SIGNATURE = ast.parse('def ramp(start, targets, num, den): pass').body[0].args

_ALLOWED = (
    ast.Assign, ast.AugAssign, ast.If, ast.For, ast.Expr, ast.Return, ast.Continue,
    ast.List, ast.Tuple, ast.Name, ast.Constant, ast.Load, ast.Store, ast.Call,
    ast.Attribute, ast.IfExp, ast.BoolOp, ast.Compare, ast.BinOp, ast.UnaryOp,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.And, ast.Or, ast.Not,
    ast.Add, ast.Sub, ast.Mult, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd,
)


def _parse(source):
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError, ValueError, OverflowError) as exc:
        raise ValueError('invalid Python source') from exc
    require(len(tree.body) == 1 and isinstance(tree.body[0], ast.FunctionDef),
            'expected one function')
    fn = tree.body[0]
    require(fn.name == 'ramp' and ast.dump(fn.args) == ast.dump(_SIGNATURE)
            and not fn.decorator_list and fn.returns is None and not getattr(fn, 'type_params', ()),
            'expected the original ramp signature with no decorators or annotations')
    body = fn.body[1:] if ast.get_docstring(fn, clean=False) is not None else fn.body
    nodes = [node for stmt in body for node in ast.walk(stmt)]
    require(len(nodes) <= _MAX_NODES and all(isinstance(n, _ALLOWED) for n in nodes),
            'unsupported syntax or function size')
    loops = [n for n in nodes if isinstance(n, ast.For)]
    require(len(loops) == 1 and loops[0] in body and isinstance(loops[0].target, ast.Name)
            and isinstance(loops[0].iter, ast.Name) and loops[0].iter.id == 'targets',
            'expected one direct loop over targets')
    inits = [n for n in body[:body.index(loops[0])] if isinstance(n, ast.Assign)
             and isinstance(n.value, ast.List)]
    require(len(inits) == 1 and not inits[0].value.elts and len(inits[0].targets) == 1
            and isinstance(inits[0].targets[0], ast.Name), 'expected a fresh output list')
    out = inits[0].targets[0]
    require(out.id not in {'start', 'targets', 'num', 'den'} and isinstance(body[-1], ast.Return)
            and isinstance(body[-1].value, ast.Name) and body[-1].value.id == out.id,
            'return the fresh output list')
    allowed_names = {out, body[-1].value, loops[0].iter}
    calls = [n for n in nodes if isinstance(n, ast.Call)]
    for call in calls:
        require(not call.keywords, 'unexpected keyword')
        func = call.func
        if isinstance(func, ast.Name):
            require(func.id in _FUNCTIONS, 'unsupported call')
            allowed_names.add(func)
        else:
            require(isinstance(func, ast.Attribute) and func.attr == 'append'
                    and isinstance(func.value, ast.Name) and func.value.id == out.id
                    and len(call.args) == 1, 'only the result list may be appended to')
            allowed_names.add(func.value)
    callees = {c.func for c in calls}
    reserved = set(_FUNCTIONS) | {'targets', out.id, 'ramp'}
    for n in nodes:
        if isinstance(n, ast.Name):
            require(not n.id.startswith('__') and (n.id not in reserved or n in allowed_names),
                    'forbidden reference or assignment')
        elif isinstance(n, ast.Attribute):
            require(n in callees, 'unexpected attribute')
        elif isinstance(n, ast.List):
            require(n is inits[0].value, 'unexpected list')
        elif isinstance(n, ast.Tuple):
            require(isinstance(n.ctx, ast.Store) and len(n.elts) == 2
                    and all(isinstance(x, ast.Name) for x in n.elts), 'unexpected tuple')
        elif isinstance(n, ast.Constant):
            require(type(n.value) is int and n.value.bit_length() <= 64, 'expected small integer')
        elif isinstance(n, ast.Return):
            require(n is body[-1], 'unexpected early return')
    return tree


def _probes(candidate):
    task = ramp_trace.public_task()
    examples = {'public': task['public']['input'], **task['probes']}
    checks = {}
    for label, case in examples.items():
        args = (case['start'], tuple(case['targets']), case['num'], case['den'])
        expected = ramp_oracle.oracle(*args)
        issue, mutated, _ = ramp_oracle._run(candidate, *args, expected, None)
        checks[label] = issue is None and not mutated
    return checks


def _validate_result(result):
    passed = clearing(result)
    require((result['tests'], result['original_passes'], result['original_failures'])
            == (62496, 58438, 4058), 'unexpected comparison domain or baseline')
    checks = result['probe_checks']
    require(set(checks) == {'public', 'A', 'B'} and all(type(v) is bool for v in checks.values()),
            'incomplete probe checks')
    require(not passed or all(checks.values()), 'comparison passed but a required probe failed')
    return result


def _child():
    import resource
    for kind, bound in ((resource.RLIMIT_CPU, _CPU), (resource.RLIMIT_AS, _MEMORY),
                        (resource.RLIMIT_FSIZE, 0), (resource.RLIMIT_CORE, 0)):
        resource.setrlimit(kind, (bound, bound))
    raw = sys.stdin.buffer.read(_MAX_BYTES + 1)
    require(0 < len(raw) <= _MAX_BYTES, 'invalid source size')
    tree = _parse(raw.decode('utf-8'))
    env = {'__builtins__': dict(_FUNCTIONS)}
    exec(compile(tree, '<inspected ramp>', 'exec', dont_inherit=True), env)
    candidate = env['ramp']
    checks = _probes(candidate)
    result = ramp_oracle.compare(candidate, ramp_trace.starter())
    print(json.dumps(dict(result, probe_checks=checks), sort_keys=True, allow_nan=False))


def verify(source: str) -> dict:
    """Run separately inspected and approved source. Raise on unavailable evidence."""
    require(type(source) is str and 0 < len(source) <= _MAX_BYTES, 'invalid source size')
    data = source.encode('utf-8')
    require(len(data) <= _MAX_BYTES, 'invalid source size')
    entry = 'import sys; sys.path.insert(0,sys.argv[1]); from aura.ramp_check import _child; _child()'
    args = [sys.executable, '-IBS', '-c', entry, str(Path(__file__).resolve().parents[1])]
    with tempfile.TemporaryDirectory(prefix='tw-ramp-') as cwd:
        try:
            done = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  cwd=cwd, env={'PATH': os.defpath}, timeout=_WALL)
        except subprocess.TimeoutExpired as exc:
            raise ValueError('gain-ramp check exceeded its wall limit') from exc
    require(done.returncode == 0, 'gain-ramp source rejected or bounded check failed')
    return _validate_result(json.loads(done.stdout, object_pairs_hook=unique_object))
