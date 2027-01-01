"""Public helper checks, receipt-bound handoffs and offline integration checks.

Precheck and manifest creation use only public contracts. The separate grade
step runs after collection. It measures dependency use on the supplied examples,
not every possible path through a program.
"""
import ast
import builtins
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile

if __name__ == '__main__':
    # Load only the two adjacent, frozen grading modules under -I -S.
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location('_frozen', Path(__file__).with_name('comparison_grade.py'),
                                   submodule_search_locations=[])
    grader = module_from_spec(spec)
    sys.modules[spec.name] = grader
    spec.loader.exec_module(grader)
else:
    from . import cases56, comparison, comparison_grade as grader
    from .engineering import digest, require
    from .routing import _hex


def _names(case):
    parts = case['parts']
    names = [part['name'] for part in parts]
    require(len(names) == len(set(names)) == 3
            and [part['needs'] for part in parts] == [[], [], names[:2]],
            'expected two independent helpers and their consumer')
    return names


def precheck(case, name, source):
    """Run exactly the single published example in the original isolated grader."""
    require(name in _names(case)[:2], 'expected a helper')
    example = case['public_checks'][name]
    require(type(example) is list and len(example) == 1 and len(example[0]) == 2
            and type(example[0][0]) is list, 'expected one public example')
    row = grader._grade_part([(name, len(example[0][0]), source)], example)
    # 0.5.5 expects five rows. With one input, exit 61 means one correct
    # result out of five planned. Recognize only this exact one-hit outcome.
    if row == grader._result('FAIL', 'WRONG_ANSWER', 1):
        return dict(status='PASS', reason='PUBLIC_CHECK_PASSED', passed=1, total=1)
    if row['status'] not in ('FAIL', 'ERROR') or row['passed'] != 0:
        return dict(status='ERROR', reason='VERIFIER_FAILURE', passed=0, total=1)
    return dict(row, total=1)


def _helper(case, name, call, row):
    if row['status'] != 'RECEIVED':
        return None, dict(status='ERROR', reason=row['status'])
    if row.get('reply') is None:
        return None, dict(status='ERROR', reason='MISSING_REPLY')
    try:
        comparison._meter(call, row['reply'])
        sources, status = comparison._answer(call, row)
    except (ValueError, KeyError, TypeError, RecursionError):
        return None, dict(status='ERROR', reason='INVALID_RECEIPT')
    if status != 'OK':
        return None, dict(status='BLOCKED', reason=status)
    return sources[name], precheck(case, name, sources[name])


def manifest(case, trial, rows, *, lock, index, previous):
    """Bind a handoff to the frozen trial and two consecutive ledger rows.

    The caller obtains lock, index and previous from its verified prefix.
    Integrity exceptions stop the trial. A failed public example or malformed
    submission blocks only the dependent request. Neither releases any source.
    """
    require(_hex(lock) and _hex(previous) and type(index) is int and index >= 0,
            'invalid ledger position')
    key = trial['case']
    require(key in cases56.CASES and trial['arm'] == 'handoff' and len(rows) == 2,
            'expected two handoff receipts for a known assignment')
    public = {field: case[field] for field in ('title', 'parts', 'public_checks')}
    require(digest(public) == digest({field: cases56.CASES[key][field] for field in public}),
            'handoff contract changed')
    names = _names(case)
    owners = trial['assignment']['assignments']
    require(owners == {part['name']: part['skill'] for part in case['parts']}
            and len(trial['calls']) == 3
            and all(call['names'] == [name] and call['role'] == owners[name]
                    for name, call in zip(names, trial['calls'], strict=True)),
            'unexpected handoff roles or call order')
    helpers, sources = {}, {}
    for i, (name, row) in enumerate(zip(names[:2], rows, strict=True)):
        call = trial['calls'][i]
        ticket = comparison._ticket(lock, index + i, trial, call)
        require(digest(row.get('call')) == ticket['call']
                and digest(row.get('ticket')) == digest(ticket) and row.get('previous') == previous,
                'producer, request, receipt or chain mismatch')
        seconds = row.get('seconds')
        require(type(seconds) in (float, int) and math.isfinite(seconds) and seconds > 0
                and row.get('status') in ('RECEIVED', 'TIMEOUT', 'ERROR')
                and (row['status'] != 'RECEIVED' or seconds <= call['seconds']),
                'invalid producer timing or status')
        previous = digest(row)
        source, check = _helper(case, name, call, row)
        helpers[name] = dict(role=owners[name], request=ticket['call'], receipt=previous,
                             source_id=digest(source) if source is not None else None, check=check)
        if check['status'] == 'PASS':
            sources[name] = source
    checks = [item['check'] for item in helpers.values()]
    errors = [c for c in checks if c['status'] == 'ERROR']
    failures = [c for c in checks if c['status'] != 'PASS']
    status = 'ERROR' if errors else 'BLOCKED' if failures else 'PASS'
    reason = (errors or failures)[0]['reason'] if failures else 'PUBLIC_CHECKS_PASSED'
    record = dict(case=key, arm=trial['arm'], lock=lock, index=index, contract=digest(public),
                  consumer=names[2], role=owners[names[2]], template=digest(trial['calls'][2]),
                  needs=names[:2], helpers=helpers,
                  status=status, reason=reason, sources=sources if status == 'PASS' else {})
    return dict(record, id=digest(record))


def verify_manifest(saved, case, trial, rows, *, lock, index, previous):
    """Recheck the actual rows, role bindings, public examples and exact bytes."""
    current = manifest(case, trial, rows, lock=lock, index=index, previous=previous)
    require(digest(saved) == digest(current), 'handoff or producer evidence changed')
    return current


def _shadowed(program, helpers):
    for node in ast.walk(program):
        if isinstance(node, ast.FunctionDef) and node not in program.body and node.name in helpers:
            return True
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store) and node.id in helpers:
            return True
        if isinstance(node, ast.arg) and node.arg in helpers:
            return True
        if isinstance(node, ast.ExceptHandler) and node.name in helpers:
            return True
    return False


def _execute(code, functions, names, args, target=None, alternate=None):
    """Run with fresh input and namespace. Replace just one helper's return."""
    called = set()
    replaced = False

    def observe(name, fn):
        def run(*pos, **kw):
            nonlocal replaced
            value = fn(*pos, **kw)
            called.add(name)
            if name == target and type(value) is type(alternate) and not grader._equal(value, alternate):
                replaced = True
                return deepcopy(alternate)
            return value
        return run

    scope = {'__builtins__': functions.copy()}
    exec(code, scope)
    for name in names[:2]:
        scope[name] = observe(name, scope[name])
    return scope[names[2]](*deepcopy(args)), called, replaced


def _dependency_test(code, functions, names, checks):
    helpers = set(names[:2])
    correct = together = False
    for args, expected in checks[names[2]]:
        if not grader._nonempty(expected):
            continue
        try:
            result, called, _ = _execute(code, functions, names, args)
        except (MemoryError, RecursionError):
            raise
        except Exception:
            continue
        if not grader._equal(result, expected):
            continue
        correct = True
        if called != helpers:
            continue
        together = True
        # Both outputs must matter on the same correct, nonempty case.
        affected = set()
        for name in names[:2]:
            for _, alternate in checks[name]:
                try:
                    changed, _, replaced = _execute(code, functions, names, args, name, alternate)
                except (MemoryError, RecursionError):
                    raise
                except Exception:
                    continue  # An exception is not evidence of a changed result.
                if replaced and type(changed) is type(result) and not grader._equal(changed, result):
                    affected.add(name)
                    break
        if affected == helpers:
            return 41
    if not correct:
        return 54  # Preserve a baseline runtime or output failure.
    return 53 if together else 51


def _child():
    raw = sys.stdin.buffer.read(grader._LIMIT + 1)
    if len(raw) > grader._LIMIT:
        return 49
    base = grader.base
    try:
        base._isolate()
    except Exception:
        return 47
    # Mirror the 0.5.5 accepted Python subset inside this one-use process.
    base._NODES += (ast.Module, ast.Lambda, ast.Try, ast.ExceptHandler, ast.BitAnd,
                    ast.BitOr, ast.BitXor, ast.Invert, ast.LShift, ast.RShift)
    base._BUILTINS += ['isinstance', 'divmod', 'ord', 'chr', 'next', 'iter']
    base._METHODS += ['get', 'bit_count']
    functions = {key: getattr(builtins, key) for key in base._BUILTINS}
    functions.update(ValueError=ValueError, IndexError=IndexError)
    entries, checks = json.loads(raw)
    names = [name for name, _ in entries]
    body = []
    try:
        for name, source in entries:
            tree = ast.parse(source)
            if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
                return 50
            fn = tree.body[0]
            args = fn.args
            if (fn.name != name or len(args.args) != len(checks[name][0][0]) or args.posonlyargs
                    or args.kwonlyargs or args.vararg or args.kwarg or args.defaults):
                return 50
            body.append(fn)
        program = ast.Module(body=body, type_ignores=[])
        if _shadowed(program, names[:2]):
            return 52
        if not base._allowed(program) or any(
                isinstance(node, ast.ExceptHandler) and (not isinstance(node.type, ast.Name)
                or node.type.id not in ('ValueError', 'IndexError')) for node in ast.walk(program)):
            return 46
        code = compile(program, '<handoff>', 'exec', dont_inherit=True)
        return _dependency_test(code, functions, names, checks)
    except (SyntaxError, ValueError, OverflowError):
        return 42
    except (MemoryError, RecursionError):
        return 48


def _integration(entries, checks):
    payload = json.dumps([entries, checks], ensure_ascii=False).encode()
    if len(payload) > grader._LIMIT:
        return grader._result('ERROR', 'REQUEST_TOO_LARGE')
    command = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve())]
    try:
        with tempfile.TemporaryDirectory() as work:
            child = subprocess.run(command, input=payload, cwd=work, env={}, timeout=5,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return grader._result('ERROR', 'VERIFIER_TIMEOUT')
    except OSError:
        return grader._result('ERROR', 'ISOLATION_UNAVAILABLE')
    code = child.returncode
    if code == -signal.SIGXCPU:
        code = 48
    if code == 41:
        return grader._result('PASS', 'HELPER_RESULTS_USED', grader._COUNT)
    if code == 54:
        return grader._result('FAIL', 'NO_CORRECT_NONEMPTY_RESULT')
    reasons = {50:'SIGNATURE_MISMATCH', 51:'MISSING_HANDOFF', 52:'SHADOWED_HELPER',
               53:'UNUSED_HELPER_RESULT'}
    if code in reasons:
        return grader._result('FAIL', reasons[code])
    if code in (42, 46, 47, 48):
        return grader._result('ERROR' if code == 47 else 'FAIL', grader.base._RESULTS[code][1])
    return grader._result('ERROR', 'VERIFIER_FAILURE')


def grade(case, sources):
    """Apply the same final-use requirement to every arm, including solo."""
    report = grader.grade(case, sources)
    names = _names(case)
    final = report['parts'][names[2]]
    if final['status'] in ('BLOCKED', 'ERROR') or final['reason'] not in (
            'ALL_CHECKS_PASSED', 'RUNTIME_EXCEPTION', 'WRONG_ANSWER', 'MISSING_HANDOFF'):
        return report
    checked = _integration([(name, sources[name]) for name in names], case['checks'])
    if checked['status'] == 'PASS':
        return report
    if (checked['reason'] == 'NO_CORRECT_NONEMPTY_RESULT' and
            final['status'] == 'FAIL' and final['passed'] == 0):
        return report
    report['parts'][names[2]] = checked
    report['passed'] -= final['passed']
    report['status'] = checked['status']
    return report


if __name__ == '__main__':
    os._exit(_child())
