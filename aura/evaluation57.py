"""Offline component and dependency checks for the 0.5.7 development branch.

Contracts are trusted inputs. Candidate Python is parsed and executed only by
the existing Linux evaluator children. No dispatch, provider access or retries.
"""
import ast
from collections import Counter
from copy import deepcopy
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    # -I -S removes both the checkout and site-packages. Restore only the
    # directory containing this trusted package, never the caller's directory.
    if not (sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode):
        raise SystemExit('Use the evaluation57 Python API')
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aura import comparison_grade as components, handoff56
from aura.engineering import require

_ADDED_METHODS = ('add', 'fromkeys')


def language_guide():
    methods = sorted(set(components.base._METHODS) | {'get', 'bit_count', *_ADDED_METHODS})
    return ('Use unannotated Python functions with positional parameters. '
            'Avoid imports, decorators, globals, defaults, variadic arguments, yield and classes. '
            'Allowed method names are ' + ', '.join(methods) + '. '
            'In the final function, call both helpers directly and use their results together '
            'on at least one correct, nonempty case. '
            'Single local aliases of the supplied functions are allowed. '
            'Never redefine a helper or assign to its name.')


_original_allowed = components.base._allowed


def _with_local_aliases(program):
    """Recognize simple local bindings for validation only.

    The original syntax tree is compiled unchanged. The runtime observations
    always follow the real, wrapped helper objects, including aliased calls.
    """
    if _original_allowed(program):
        return True
    if not isinstance(program, ast.Module) or len(program.body) != 3:
        return False
    probe = deepcopy(program)
    consumer = probe.body[-1]
    helpers = {f.name for f in probe.body[:2]}
    if handoff56._shadowed(probe, helpers):
        return False
    nodes = list(ast.walk(consumer))
    bound = Counter(n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store))
    bound.update(n.arg for n in nodes if isinstance(n, ast.arg))
    bound.update(n.name for n in nodes if isinstance(n, (ast.ExceptHandler, ast.FunctionDef)))
    aliases = {}
    for stmt in consumer.body:
        if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name) and isinstance(stmt.value, ast.Name)
                and stmt.value.id in helpers):
            alias = stmt.targets[0].id
            if bound[alias] == 1 and not alias.startswith('__'):
                aliases[alias] = stmt.value.id
    if not aliases:
        return False
    for node in nodes:
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in aliases:
            node.func.id = aliases[node.func.id]
    return _original_allowed(probe)


def _result(state, reason, total, passed=0):
    return dict(status=state, reason=reason, total=total, passed=passed)


def _run(mode, payload, total):
    """Use the same subset for public, private and dependency checks."""
    try:
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode()
    except UnicodeError:
        return _result('FAIL', 'INVALID_UTF8', total)
    if len(data) > components._LIMIT:
        return _result('ERROR', 'REQUEST_TOO_LARGE', total)
    try:
        with tempfile.TemporaryDirectory() as cwd:
            result = subprocess.run(
                [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()), mode],
                input=data, env={}, cwd=cwd, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, timeout=5)
    except subprocess.TimeoutExpired:
        return _result('ERROR', 'VERIFIER_TIMEOUT', total)
    except OSError:
        return _result('ERROR', 'ISOLATION_UNAVAILABLE', total)
    code = result.returncode
    if mode == 'values':
        normal, exception = components._NORMAL, components._EXCEPTION
        if normal <= code <= normal + total:
            correct = code - normal
            if correct == total:
                return _result('PASS', 'ALL_CHECKS_PASSED', total, total)
            return _result('FAIL', 'WRONG_ANSWER', total, correct)
        if exception <= code < exception + total:
            return _result('FAIL', 'RUNTIME_EXCEPTION', total, code - exception)
    elif mode == 'use' and code == 41:
        return _result('PASS', 'HELPER_RESULTS_USED', total, total)
    if code == -signal.SIGXCPU:
        code = 48
    reasons = {50: 'SIGNATURE_MISMATCH', 51: 'MISSING_HELPER_CALL',
               52: 'SHADOWED_HELPER', 53: 'UNUSED_HELPER_RESULT',
               54: 'NO_CORRECT_NONEMPTY_RESULT'}
    if code in reasons:
        return _result('FAIL', reasons[code], total)
    if code == 46:
        return _result('UNSUPPORTED', 'UNSUPPORTED_SYNTAX', total)
    if code in (42, 47, 48):
        return _result(*components.base._RESULTS[code], total)
    return _result('ERROR', 'VERIFIER_FAILURE', total)


def _values(names, sources, checks):
    rows = checks[names[-1]]
    entries = [(name, len(checks[name][0][0]), sources[name]) for name in names]
    try:
        if not all(components.base._valid(source) for _, _, source in entries):
            return _result('FAIL', 'INVALID_RESPONSE', len(rows))
    except UnicodeError:
        return _result('FAIL', 'INVALID_UTF8', len(rows))
    return _run('values', [entries, rows], len(rows))


def _example(public, name):
    rows = public['public_checks'][name]
    require(type(rows) is list and len(rows) == 1 and type(rows[0]) is list
            and len(rows[0]) == 2 and type(rows[0][0]) is list, 'expected one example')
    return rows


def public_helper(public, name, source):
    """Use only one published example. This never confers private credit."""
    require(name in handoff56._names(public)[:2], 'expected a direct helper')
    rows = _example(public, name)
    result = _values([name], {name: source}, {name: rows})
    if result['status'] == 'PASS':
        result['reason'] = 'PUBLIC_EXAMPLE_PASSED'
    return result


def public_observations(public, sources):
    """Provisional feedback only. Do not reuse private rows as public alternates."""
    names = handoff56._names(public)
    require(type(sources) is dict and set(sources) <= set(names), 'invalid sources')
    examples = {n: _example(public, n) for n in names}
    observations = {}
    for name in names[:2]:
        observations[name] = (public_helper(public, name, sources[name]) if name in sources
                              else _result('BLOCKED', 'MISSING_SOURCE', 1))
    last = names[-1]
    if any(row['status'] != 'PASS' for row in observations.values()):
        result = _result('BLOCKED', 'PREREQUISITE', 1)
    elif last not in sources:
        result = _result('BLOCKED', 'MISSING_SOURCE', 1)
    elif not components._nonempty(examples[last][0][1]):
        result = _result('BLOCKED', 'NEED_NONEMPTY_EXAMPLE', 1)
    else:
        result = _values(names, sources, examples)
        if result['status'] == 'PASS':
            result['reason'] = 'PUBLIC_EXAMPLE_PASSED'
    observations[last] = result
    return dict(scope='PUBLIC_ONLY', observations=observations)


def grade(case, sources):
    """Require five checks per function and optionally five additional boundary rows.

    Supplemental checks are an explicit part of the trusted case. They have
    their own denominator and cannot silently change a historical score.
    """
    names = components._shape(case)
    require(names == handoff56._names(case), 'inconsistent contract')
    require(type(sources) is dict and set(sources) <= set(names), 'invalid sources')
    checks = case['checks']
    extra = case.get('boundary_checks', {})
    require(type(extra) is dict and set(extra) <= set(names[:2]), 'invalid boundary checks')
    if extra:
        components._shape(dict(case, checks={**checks, **extra}))
        for name, rows in extra.items():
            require(len(rows[0][0]) == len(checks[name][0][0]), 'boundary arity changed')
    parts, boundary = {}, {}
    for part in case['parts']:
        name = part['name']
        deps = part['needs']
        if any(parts[dep]['status'] != 'PASS' or
               (dep in boundary and boundary[dep]['status'] != 'PASS') for dep in deps):
            parts[name] = _result('BLOCKED', 'PREREQUISITE', components._COUNT)
            continue
        if name not in sources:
            parts[name] = _result('BLOCKED', 'MISSING_SOURCE', components._COUNT)
            if name in extra:
                boundary[name] = _result('BLOCKED', 'MISSING_SOURCE', components._COUNT)
            continue
        current = _values([*deps, name], sources, checks)
        if name in extra:
            boundary[name] = _values([name], sources, extra)
        if deps and current['reason'] in (
                'ALL_CHECKS_PASSED', 'WRONG_ANSWER', 'RUNTIME_EXCEPTION', 'MISSING_HELPER_CALL'):
            # A numerical match alone cannot establish that both helper results
            # mattered on one correct, nonempty input.
            use = _run('use', [[(n, sources[n]) for n in names], checks], components._COUNT)
            no_witness = (use['reason'] == 'NO_CORRECT_NONEMPTY_RESULT'
                          and current['passed'] == 0)
            if use['status'] != 'PASS' and not no_witness:
                current = use
        parts[name] = current
    all_rows = [*parts.values(), *boundary.values()]
    states = {r['status'] for r in all_rows}
    state = next(x for x in ('ERROR', 'UNSUPPORTED', 'FAIL', 'BLOCKED', 'PASS') if x in states)
    return dict(status=state, parts=parts, boundary=boundary,
                passed=sum(r['passed'] for r in all_rows),
                total=sum(r['total'] for r in all_rows))


if __name__ == '__main__':
    # One isolated process per check. Never change either historical module
    # in the caller. Both _child functions install their original limits and
    # seccomp filter before parsing candidate text.
    components.base._allowed = _with_local_aliases
    components.base._METHODS = [*components.base._METHODS, *_ADDED_METHODS]
    if sys.argv[1:] == ['values']:
        os._exit(components._child())
    if sys.argv[1:] == ['use']:
        os._exit(handoff56._child())
    os._exit(49)
