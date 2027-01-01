"""Offline HumanEval/10–29 and first five sanitized MBPP calibration tasks.

Only issue the prompt projection to a worker. Grade the response parser's
accepted text verbatim. All candidate parsing, compilation and execution are
in a restricted Linux child. Unsupported programs and infrastructure failures
remain distinct from failing tests. No general-purpose execution service.
"""
import ast
import builtins
import collections
import gzip
import hashlib
import heapq
import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import typing

if __name__ == '__main__':
    # Isolated Python omits the source directory. Load just the adjacent,
    # frozen helper module, without adding the working directory to sys.path.
    from importlib.util import module_from_spec, spec_from_file_location
    spec = spec_from_file_location('_frozen', Path(__file__).with_name('human_eval.py'))
    base = module_from_spec(spec)
    spec.loader.exec_module(base)
else:
    from . import human_eval as base


VERSION = 'he10-29-mbpp-calibration-1'
MBPP_SHA256 = 'ca95deaa9a01ef0a6f439f88bcf0dd3db3563d22f22aad6cae04ebb9a8d8c8e9'
HELPER_SHA256 = '6f0b55078976befb0db49da8c5ba2a64b9d85773045bdd994b05d5a02f17dc20'
# Public signatures only. In particular the first definition of task 6
# in the reference file is a private helper, not the tested entry point.
_SIGNATURES = {
    2: ('similar_elements', ('test_tup1', 'test_tup2')),
    3: ('is_not_prime', ('n',)),
    4: ('heap_queue_largest', ('nums', 'n')),
    6: ('differ_At_One_Bit_Pos', ('a', 'b')),
    7: ('find_char_long', ('text',)),
}


def _pinned(path, size, expected):
    with path.open('rb') as f:
        raw = f.read(size + 1)
    if len(raw) != size or hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError('expected unmodified benchmark data')
    return raw


def _rows(root):
    root = Path(root)
    if hashlib.sha256(Path(base.__file__).read_bytes()).hexdigest() != HELPER_SHA256:
        raise ValueError('the shared 0.5.0 verifier has changed')
    he = _pinned(root/'human-eval'/'HumanEval.jsonl.gz', 44877, base.SHA256)
    mb = _pinned(root/'mbpp'/'sanitized-mbpp.json', 255053, MBPP_SHA256)
    rows = [json.loads(line) for line in gzip.decompress(he).splitlines()[10:30]]
    problems = {row['task_id']: row for row in rows}
    for row in json.loads(mb)[:5]:
        key = row['task_id']
        name, args = _SIGNATURES[key]
        prompt = row['prompt'] + '\nRequired signature: def ' + name + '(' + ', '.join(args) + '):'
        problems[f'MBPP/{key}'] = dict(prompt=prompt, entry_point=name, args=args,
            test='\n'.join(row['test_imports'] + row['test_list']))
    return problems


def tasks(root):
    """Keep reference bodies, assertion lists and metadata outside the worker packet."""
    return {key: row['prompt'] for key, row in _rows(root).items()}


_LIBRARIES = {
    'math': dict(sqrt=math.sqrt, gcd=math.gcd),
    'heapq': dict(nlargest=heapq.nlargest),
    're': dict(findall=re.findall),
    'collections': dict(Counter=collections.Counter),
}
_TYPING = dict(List=typing.List, Optional=typing.Optional, Tuple=typing.Tuple, Any=typing.Any)


def _library(name, globals=None, locals=None, fromlist=(), level=0):
    """Only resolve these specific functions already loaded before isolation."""
    if level or name not in (*_LIBRARIES, 'typing'):
        raise ImportError
    return SimpleNamespace(**(_TYPING if name == 'typing' else _LIBRARIES[name]))


def _permitted(tree, supplied):
    # This executes only once, in a private copy of the frozen module in
    # a one-use child. Reuse its attribute, decorator and call restrictions.
    base._NODES += (ast.Module, ast.Lambda, ast.Import, ast.ImportFrom, ast.alias,
                    ast.BitAnd, ast.BitOr, ast.BitXor, ast.Invert, ast.LShift, ast.RShift)
    base._METHODS += ['swapcase', 'islower', 'isupper', 'isalpha', 'get', 'bit_count']
    base._METHODS += [symbol for library in _LIBRARIES.values() for symbol in library]
    base._BUILTINS += ['bin', 'isinstance', 'ord', 'chr', 'divmod']
    functions = {n: getattr(builtins, n) for n in base._BUILTINS}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name not in _LIBRARIES for a in node.names):
                return None
        if isinstance(node, ast.ImportFrom):
            if node in supplied and node.module == 'typing':
                continue
            if node.level or node.module not in _LIBRARIES:
                return None
            for alias in node.names:
                if alias.name not in _LIBRARIES[node.module]:
                    return None
                base._BUILTINS.append(alias.asname or alias.name)
    if not base._allowed(tree):
        return None
    return dict(__builtins__=dict(functions, __import__=_library))


def _program(row, raw):
    if 'args' in row:
        tree = ast.parse(raw)
        if any(not isinstance(node, (ast.FunctionDef,ast.Import,ast.ImportFrom))
               for node in tree.body):
            return 50
        entries = [n for n in tree.body if isinstance(n,ast.FunctionDef)
                   and n.name==row['entry_point']]
        if len(entries)!=1:
            return 50
        args = entries[0].args
        if (tuple(n.arg for n in args.args)!=row['args'] or args.posonlyargs or args.kwonlyargs
                or args.vararg or args.kwarg or args.defaults):
            return 50
        supplied = ()
    else:
        prefix = ast.parse(row['prompt'])
        tree = ast.parse(row['prompt'] + raw)
        entry = tree.body[-1]
        if (len(tree.body)!=len(prefix.body) or not isinstance(entry,ast.FunctionDef)
                or entry.name!=row['entry_point'] or len(entry.body)<=len(prefix.body[-1].body)):
            return 43
        supplied = tree.body[:-1]
    scope = _permitted(tree, supplied)
    if scope is None:
        return 46
    # Keep the entire tree, including the supplied palindrome helper, and any
    # solution helpers. Select only the designated entry point for the harness.
    return compile(tree, '<accepted response>', 'exec'), scope


def _child():
    row = _rows(Path(sys.argv[1]))[sys.argv[2]]
    payload = sys.stdin.buffer.read(base._MAX + 1)
    try:
        base._isolate()
    except Exception:
        return 47
    raw = payload.decode('utf-8')
    if not base._valid(raw):
        return 43
    try:
        program = _program(row, raw)
        if isinstance(program, int):
            return program
        code, scope = program
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return 42
    tests = compile(row['test'], '<original assertions>', 'exec', optimize=0)
    harness = {}
    if 'args' not in row:
        exec(tests, harness)
    try:
        exec(code, scope)
        fn = scope[row['entry_point']]
        if 'args' in row:
            exec(tests, {row['entry_point']: fn})
        else:
            harness['check'](fn)
    except AssertionError:
        return 44
    except (MemoryError, RecursionError):
        return 48
    except BaseException:
        return 45
    return 41


def grade(root, task, accepted_text):
    """Return a verdict with a distinct error on missing or ungradable evidence."""
    try:
        path = Path(root).resolve()
        if type(task) is not str or task not in tasks(path):
            return dict(status='ERROR', reason='UNKNOWN_TASK')
    except (OSError, TypeError, ValueError, RuntimeError):
        return dict(status='ERROR', reason='INVALID_DATASET')
    try:
        if not base._valid(accepted_text):
            return dict(status='FAIL', reason='INVALID_RESPONSE')
        payload = accepted_text.encode('utf-8')
    except UnicodeError:
        return dict(status='FAIL', reason='INVALID_UTF8')
    command = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()), str(path), task]
    try:
        with tempfile.TemporaryDirectory() as work:
            result = subprocess.run(command, cwd=work, env={}, input=payload, timeout=5,
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return dict(status='ERROR', reason='VERIFIER_TIMEOUT')
    except OSError:
        return dict(status='ERROR', reason='ISOLATION_UNAVAILABLE')
    code = result.returncode
    if code == -signal.SIGXCPU:
        return dict(status='FAIL', reason='RESOURCE_LIMIT')
    if code == 50:
        return dict(status='FAIL', reason='SIGNATURE_MISMATCH')
    status, reason = base._RESULTS.get(code, base._RESULTS[49])
    return dict(status=status, reason=reason)


if __name__ == '__main__':
    os._exit(_child())
