"""Single-example public evidence. No hidden checks or substitute test cases.

Use the frozen comparison child with evaluation57's language extensions. A
trace on that grader's frame observes the values it already measured. The
seccomp filter still forbids writes. Only the trusted reporter puts a bounded
JSON result into a pre-mapped, anonymous page.
"""
import ast
import hashlib
import json
import math
import mmap
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit('Use the diagnose58 Python API')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura import comparison_grade as grader, design, evaluation57, handoff56
from aura.engineering import require

_PAGE = 4096
_READY = 81


def _error(reason):
    return dict(status='ERROR', reason=reason)


def _run(mode, data):
    if len(data) > grader._LIMIT:
        return _error('REQUEST_TOO_LARGE')
    try:
        with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryFile(dir=cwd) as result:
            result.truncate(_PAGE)
            fd = result.fileno()
            child = subprocess.run(
                [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()), mode, str(fd)],
                cwd=cwd, env={}, pass_fds=(fd,), input=data, timeout=5,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if child.returncode == _READY:
                return json.loads(result.read(_PAGE).rstrip(b'\0'))
            if child.returncode == -signal.SIGXCPU:
                return dict(status='FAIL', reason='RESOURCE_LIMIT')
            if child.returncode == 47:
                return _error('ISOLATION_UNAVAILABLE')
    except subprocess.TimeoutExpired:
        return _error('VERIFIER_TIMEOUT')
    except OSError:
        return _error('ISOLATION_UNAVAILABLE')
    except ValueError:
        pass
    return _error('VERIFIER_FAILURE')


def fingerprint(source):
    """Hash a location-free Python AST. Rejected text keeps its byte identity."""
    require(type(source) is str, 'expected Python source')
    raw = source.encode('utf-8', 'surrogatepass')
    if len(raw) <= grader.base._MAX:
        report = _run('fingerprint', raw)
        require(report.get('status') != 'ERROR', 'fingerprint verifier failed')
        if 'digest' in report:
            return report['digest']
    return hashlib.sha256(raw).hexdigest()


def _data(value):
    return value is None or type(value) in (bool, int, str) or (
        type(value) is list and all(_data(x) for x in value))


def inspect(public, sources, name):
    """Diagnose one component. Callers gate consumers on passing public helpers."""
    require(type(public) is dict and set(public) == {'level', 'title', 'parts', 'public_checks'}
            and type(public['level']) is str and type(public['title']) is str
            and type(public['parts']) is list and type(public['public_checks']) is dict
            and all(type(p) is dict and set(p) == {'skill', 'spec', 'name', 'needs'}
                    and design._name(p['name']) and type(p['spec']) is str and type(p['skill']) is str
                    for p in public['parts']),
            'expected public contract')
    names = handoff56._names(public)
    require(name in names and set(public['public_checks']) == set(names)
            and type(sources) is dict and set(sources) <= set(names), 'unexpected component')
    checks = {n: evaluation57._example(public, n) for n in names}
    require(all(_data(rows) for rows in checks.values()), 'invalid public example data')
    keys = names if name == names[-1] else [name]
    if any(n not in sources for n in keys[:-1]):
        return dict(status='BLOCKED', reason='PREREQUISITE')
    if name not in sources:
        return dict(status='BLOCKED', reason='MISSING_SOURCE')
    if len(keys) > 1 and not grader._nonempty(checks[name][0][1]):
        return dict(status='BLOCKED', reason='NEED_NONEMPTY_EXAMPLE')
    entries = [(n, len(checks[n][0][0]), sources[n]) for n in keys]
    try:
        if not all(grader.base._valid(src) for _, _, src in entries):
            return dict(status='FAIL', reason='INVALID_RESPONSE')
        data = json.dumps([entries, checks[name]], ensure_ascii=False, allow_nan=False).encode()
    except UnicodeError:
        return dict(status='FAIL', reason='INVALID_UTF8')
    return _run('inspect', data)


def _summary(value):
    """Only short numeric results leave the child verbatim. Never stringify candidate objects."""
    remaining = 24

    def small(item, depth):
        nonlocal remaining
        remaining -= 1
        if remaining < 0:
            return False
        if type(item) is list:
            return depth > 0 and all(small(v, depth - 1) for v in item)
        return (item is None or type(item) is bool or type(item) is int and item.bit_length() <= 64
                or type(item) is float and math.isfinite(item))

    if small(value, 3):
        return value
    info = dict(type=type(value).__name__)
    if type(value) in (list, tuple, dict, set, str, bytes):
        info['length'] = len(value)
    return info


def _discarded(consumer, helpers):
    """Only flag helpers whose every reference demonstrably discards the result."""
    nodes = list(ast.walk(consumer))
    reads = {}
    for node in nodes:
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            reads.setdefault(node.id, set()).add(node)
    assignments = [(s.targets[0].id, s.value) for s in nodes if isinstance(s, ast.Assign)
                   and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name)]
    discarded = [n.value for n in nodes if isinstance(n, ast.Expr)]
    discarded.extend(value for target, value in assignments if target not in reads)
    ignored = {call.func for call in discarded if isinstance(call, ast.Call)}
    # A single local alias can also be called as a bare expression.
    for target, value in assignments:
        if target in reads and reads[target] <= ignored:
            ignored.add(value)
    return [h for h in helpers if h in reads and reads[h] <= ignored]


def _shadowed(function, helpers):
    unit = ast.Module(body=[function], type_ignores=[])
    return [n for n in helpers if handoff56._shadowed(unit, {n})]


def _evidence(code, state, exception):
    if code in (47, 48):
        status, reason = grader.base._RESULTS[code]
        return dict(status=status, reason=reason)
    helpers = [n for n, _, _ in state.get('entries', [])[:-1]]
    # The frozen dependency grader vetoes bindings in any of the three
    # functions. A consumer rewrite cannot change a read-only helper.
    for fn in state.get('body', [])[:len(helpers)]:
        shadowed = _shadowed(fn, helpers)
        if shadowed:
            return dict(status='BLOCKED', reason='SHADOWED_HELPER', owner=fn.name, helpers=shadowed)
    if code == 46:
        return dict(status='UNSUPPORTED', reason='UNSUPPORTED_SYNTAX')
    if code == 50:
        return dict(status='FAIL', reason='SIGNATURE_MISMATCH')
    if code == 42:
        return dict(status='FAIL', reason='INVALID_PYTHON')
    if code not in (51, grader._NORMAL, grader._NORMAL + 1, grader._EXCEPTION):
        return _error('VERIFIER_FAILURE')
    consumer = state['program'].body[-1]
    shadowed = _shadowed(consumer, helpers)
    if shadowed:
        return dict(status='FAIL', reason='SHADOWED_HELPER', helpers=shadowed)
    if code == grader._EXCEPTION:
        return dict(status='FAIL', reason='RUNTIME_EXCEPTION', exception=exception)
    if code == 51:
        missing = [n for n in helpers if n not in state['calls']]
        return dict(status='FAIL', reason='MISSING_HELPER_CALL', helpers=missing)
    if code == grader._NORMAL:
        return dict(status='FAIL', reason='WRONG_ANSWER', actual=_summary(state['actual']),
                    expected=_summary(state['expected']))
    unused = _discarded(consumer, helpers) if helpers else []
    if unused:
        return dict(status='FAIL', reason='UNUSED_HELPER_RESULT', helpers=unused)
    return dict(status='PASS', reason='PUBLIC_EXAMPLE_PASSED')


def _observe():
    # Only in the one-use interpreter. Leave the candidate, its namespace,
    # the grader's checks and the host's modules untouched.
    grader.base._allowed = evaluation57._with_local_aliases
    grader.base._METHODS = [*grader.base._METHODS, *evaluation57._ADDED_METHODS]
    report = {}
    exception = 'Exception'

    def trace(frame, event, arg):
        nonlocal exception
        if frame.f_code is not grader._child.__code__:
            return None
        frame.f_trace_lines = False
        if event == 'exception':
            if arg[0].__module__ == 'builtins':
                exception = arg[0].__name__
        if event == 'return':
            report.update(_evidence(arg, frame.f_locals, exception))
        return trace

    sys.settrace(trace)
    try:
        grader._child()
    finally:
        sys.settrace(None)
    return report or _error('VERIFIER_FAILURE')


def _fingerprint():
    raw = sys.stdin.buffer.read(grader.base._MAX + 1)
    try:
        grader.base._isolate()
    except Exception:
        os._exit(47)
    try:
        tree = ast.parse(raw.decode())
        compile(tree, '<candidate>', 'exec', dont_inherit=True)
        return dict(digest=hashlib.sha256(ast.dump(tree).encode()).hexdigest())
    except (SyntaxError, ValueError, OverflowError, RecursionError, MemoryError):
        return dict(status='FAIL', reason='INVALID_PYTHON')


if __name__ == '__main__':
    page = mmap.mmap(int(sys.argv[2]), _PAGE)
    os.close(int(sys.argv[2]))
    report = {'inspect': _observe, 'fingerprint': _fingerprint}[sys.argv[1]]()
    page.write(json.dumps(report, allow_nan=False).encode())
    os._exit(_READY)
