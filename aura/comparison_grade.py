"""Independent, fixed-denominator grading for the three-way local comparison.

Every component runs in a fresh restricted Linux child. A report requires both
independent components to pass. Only numbers and verdicts leave the child.
These controls cover short Python functions on a trusted benchmark host.
"""

import ast
import builtins
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    # Isolated Python omits the package from sys.path. As in exercises51,
    # load just the reviewed helper adjacent to this module.
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location('_grader', Path(__file__).with_name('human_eval.py'))
    base = module_from_spec(spec)
    spec.loader.exec_module(base)
else:
    from . import human_eval as base


_COUNT = 5
# Explicit child exit codes keep candidate stdout out of the scoring path.
_NORMAL = 60
_EXCEPTION = 70
_LIMIT = 384 * 1024


def _shape(case):
    """Reject malformed oracle data before any child or candidate execution."""
    parts = case['parts']
    checks = case['checks']
    names = [part['name'] for part in parts]
    if (len(names) != 3 or len(set(names)) != 3 or set(names) != set(checks)
            or not all(name.isidentifier() and not name.startswith('__') for name in names)
            or [p['needs'] for p in parts] != [[], [], names[:2]]):
        raise ValueError('expected two independent functions and one integration')

    def data(x):
        return x is None or type(x) in (bool, int, str) or (
            type(x) is list and all(data(item) for item in x))

    for rows in checks.values():
        if not isinstance(rows, list) or len(rows) != _COUNT:
            raise ValueError('expected five checks per function')
        arities = set()
        for args, expected in rows:
            if not (type(args) is list and data(args) and data(expected)):
                raise ValueError('invalid comparison check')
            arities.add(len(args))
        if len(arities) != 1:
            raise ValueError('inconsistent comparison arity')
    return names


def _equal(actual, expected):
    """Do not let True, 1 and 1.0 earn interchangeable credit, even in lists."""
    if type(actual) is not type(expected):
        return False
    if type(expected) is list:
        return len(actual) == len(expected) and all(
            _equal(a, e) for a, e in zip(actual, expected))
    return actual == expected


def _observe(fn, name, calls):
    def observed(*args, **kwargs):
        result = fn(*args, **kwargs)
        calls.add(name)
        return result
    return observed


def _nonempty(expected):
    # Empty ring and alarm reports carry an empty sequence as field zero.
    # Empty dispatches are []. Invalid alarm thresholds return None.
    if type(expected) is list:
        return bool(expected) and expected[0] != []
    return expected is not None


def _child():
    raw = sys.stdin.buffer.read(_LIMIT + 1)
    if len(raw) > _LIMIT:
        return 49
    try:
        base._isolate()
    except Exception:
        return 47
    # All answer parsing, compilation and execution is after isolation. Extend
    # only this one-use copy of the existing coding benchmark's Python subset.
    base._NODES += (ast.Module, ast.Lambda, ast.Try, ast.ExceptHandler,
                    ast.BitAnd, ast.BitOr, ast.BitXor,
                    ast.Invert, ast.LShift, ast.RShift)
    base._BUILTINS += ['isinstance', 'divmod', 'ord', 'chr', 'next', 'iter']
    base._METHODS += ['get', 'bit_count']
    functions = {key: getattr(builtins, key) for key in base._BUILTINS}
    errors = {'ValueError': ValueError, 'IndexError': IndexError}
    functions.update(errors)
    entries, checks = json.loads(raw)
    body = []
    try:
        for name, arity, source in entries:
            tree = ast.parse(source)
            if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
                return 50
            fn = tree.body[0]
            args = fn.args
            if (fn.name != name or len(args.args) != arity or args.posonlyargs
                    or args.kwonlyargs or args.vararg or args.kwarg or args.defaults):
                return 50
            body.append(fn)
        program = ast.Module(body=body, type_ignores=[])
        if any(isinstance(node, ast.ExceptHandler)
               and (not isinstance(node.type, ast.Name) or node.type.id not in errors)
               for node in ast.walk(program)):
            return 46
        if not base._allowed(program):
            return 46
        code = compile(program, '<candidate>', 'exec', dont_inherit=True)
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return 42
    passed = 0
    outcome = _NORMAL
    needs = {entry[0] for entry in entries[:-1]}
    combined = not needs
    for args, expected in checks:
        calls = set()
        scope = {'__builtins__': functions.copy()}
        try:
            exec(code, scope)
            for key in needs:
                scope[key] = _observe(scope[key], key, calls)
            actual = scope[entries[-1][0]](*args)
            if _nonempty(expected) and calls == needs:
                combined = True
            passed += int(_equal(actual, expected))
        except (MemoryError, RecursionError):
            return 48
        except BaseException:
            outcome = _EXCEPTION
    if not combined and (passed or outcome == _NORMAL):
        return 51
    return outcome + passed


def _result(status, reason, passed=0):
    return dict(status=status, reason=reason, passed=passed, total=_COUNT)


def _grade_part(entries, checks):
    try:
        if not all(base._valid(source) for _, _, source in entries):
            return _result('FAIL', 'INVALID_RESPONSE')
        payload = json.dumps([entries, checks], ensure_ascii=False).encode()
    except UnicodeError:
        return _result('FAIL', 'INVALID_UTF8')
    if len(payload) > _LIMIT:
        return _result('ERROR', 'REQUEST_TOO_LARGE')
    command = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve())]
    try:
        with tempfile.TemporaryDirectory() as work:
            child = subprocess.run(command, input=payload, cwd=work, env={}, timeout=5,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return _result('ERROR', 'VERIFIER_TIMEOUT')
    except OSError:
        return _result('ERROR', 'ISOLATION_UNAVAILABLE')
    code = child.returncode
    if code == _NORMAL + _COUNT:
        return _result('PASS', 'ALL_CHECKS_PASSED', _COUNT)
    if _NORMAL <= code < _NORMAL + _COUNT:
        return _result('FAIL', 'WRONG_ANSWER', code - _NORMAL)
    if _EXCEPTION <= code < _EXCEPTION + _COUNT:
        return _result('FAIL', 'RUNTIME_EXCEPTION', code - _EXCEPTION)
    if code == -signal.SIGXCPU:
        code = 48
    if code == 50:
        return _result('FAIL', 'SIGNATURE_MISMATCH')
    if code == 51:
        return _result('FAIL', 'MISSING_HANDOFF')
    if code in (42, 46, 47, 48):
        return _result('ERROR' if code == 47 else 'FAIL', base._RESULTS[code][1])
    return _result('ERROR', 'VERIFIER_FAILURE')


def grade(case, sources):
    """Score a partial or full set of function sources without model feedback.

    Missing or blocked work earns zero of its five planned checks. An ERROR
    means the verifier itself could not complete and invalidates comparison.
    """
    names = _shape(case)
    if not isinstance(sources, dict) or not set(sources).issubset(names):
        raise ValueError('unexpected source inventory')
    checks = case['checks']
    rows = {}
    for part in case['parts']:
        name = part['name']
        if any(rows[k]['status'] != 'PASS' for k in part['needs']):
            rows[name] = _result('BLOCKED', 'PREREQUISITE')
        elif name not in sources:
            rows[name] = _result('BLOCKED', 'MISSING_SOURCE')
        else:
            entries = [(key, len(checks[key][0][0]), sources[key])
                       for key in [*part['needs'], name]]
            rows[name] = _grade_part(entries, checks[name])
    states = {row['status'] for row in rows.values()}
    status = next(s for s in ('ERROR', 'FAIL', 'BLOCKED', 'PASS') if s in states)
    return dict(status=status, passed=sum(r['passed'] for r in rows.values()),
                total=_COUNT * len(names), parts=rows)


if __name__ == '__main__':
    os._exit(_child())
