"""Single-completion local check of the first ten OpenAI HumanEval problems.

Append the raw answer (1..16384 UTF-8 bytes, no Markdown fences) to the exact
prompt. Require a nonempty function body extension. Never extract or repair code.
Use the original check(candidate) assertions in separate trusted globals. This
is a restricted Python subset on Linux with libseccomp. Unsupported constructs
and verifier failures are ungraded. It is neither the full benchmark nor an
execution service for arbitrary hostile code.
"""
import ast
import builtins
import gzip
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile


VERSION = 'humaneval-first10-1'
SHA256 = 'b796127e635a67f93fb35c04f4cb03cf06f38c8072ee7cee8833d7bee06979ef'
_MAX = 16384
# Only this explicit child result can award credit. An ordinary process exit cannot.
_RESULTS = {
    41: ('PASS', 'ALL_ASSERTIONS_PASSED'),
    42: ('FAIL', 'INVALID_PYTHON'),
    43: ('FAIL', 'BODY_ONLY_REQUIRED'),
    44: ('FAIL', 'ASSERTION_FAILED'),
    45: ('FAIL', 'RUNTIME_EXCEPTION'),
    46: ('ERROR', 'UNSUPPORTED_SYNTAX'),
    47: ('ERROR', 'ISOLATION_UNAVAILABLE'),
    48: ('FAIL', 'RESOURCE_LIMIT'),
    49: ('ERROR', 'VERIFIER_FAILURE'),
}


def _rows(path):
    # Check the compressed bytes before decompression, including the other 154 rows.
    with Path(path).open('rb') as source:
        data = source.read(44877 + 1)
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError('expected the original HumanEval.jsonl.gz')
    rows = [json.loads(line) for line in gzip.decompress(data).splitlines()[:10]]
    return {row['task_id']: row for row in rows}


def tasks(path):
    """Project the pinned dataset onto public prompts, in original order."""
    return {key: row['prompt'] for key, row in _rows(path).items()}


_BUILTINS = ('abs all any bool dict enumerate filter float int len list map max min '
             'range reversed round set sorted str sum tuple zip').split()
_METHODS = ('append clear copy count endswith extend find index insert isspace join '
            'lower pop remove replace reverse sort split startswith strip upper').split()
_NODES = (
    ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign, ast.AnnAssign,
    ast.AugAssign, ast.Expr, ast.If, ast.For, ast.While, ast.Continue, ast.Break,
    ast.Pass, ast.IfExp, ast.Constant, ast.Name, ast.Load, ast.Store, ast.List,
    ast.Tuple, ast.Dict, ast.Set, ast.Slice, ast.Subscript, ast.ListComp, ast.SetComp,
    ast.DictComp, ast.GeneratorExp, ast.comprehension, ast.UnaryOp, ast.USub, ast.UAdd,
    ast.Not, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Pow, ast.BoolOp, ast.And, ast.Or, ast.Compare, ast.Eq, ast.NotEq, ast.Lt,
    ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.Is, ast.IsNot, ast.Call,
    ast.keyword, ast.Attribute,
)


def _allowed(function):
    nodes = list(ast.walk(function))
    names = set(_BUILTINS)
    methods = set()
    for node in nodes:
        if type(node) not in _NODES:
            return False
        if isinstance(node, ast.FunctionDef):
            if node.decorator_list or node.name.startswith('__'):
                return False
            names.add(node.name)
        if isinstance(node, ast.Name) and node.id.startswith('__'):
            return False
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            methods.add(node.func)
    for node in nodes:
        if isinstance(node, ast.Attribute):
            if node not in methods or node.attr not in _METHODS:
                return False
        if isinstance(node, ast.Call) and node.func not in methods:
            if not isinstance(node.func, ast.Name) or node.func.id not in names:
                return False
    return True


def _isolate():
    """Only allow memory management, basic timing, signal return and exit."""
    import ctypes as c
    import resource

    flags = sys.flags
    if sys.platform != 'linux' or not (flags.isolated and flags.no_site
                                       and flags.dont_write_bytecode and __debug__):
        raise RuntimeError('isolated Linux child required')
    resource.setrlimit(resource.RLIMIT_CPU, (2, 3))
    for kind, limit in ((resource.RLIMIT_AS, 256 << 20),
                        (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0)):
        resource.setrlimit(kind, (limit, limit))
    lib = c.CDLL('libseccomp.so.2')
    lib.seccomp_init.restype = c.c_void_p
    lib.seccomp_init.argtypes = [c.c_uint32]
    lib.seccomp_syscall_resolve_name.argtypes = [c.c_char_p]
    lib.seccomp_rule_add.argtypes = [c.c_void_p, c.c_uint32, c.c_int, c.c_uint]
    lib.seccomp_load.argtypes = [c.c_void_p]
    context = lib.seccomp_init(0x00050001)  # SCMP_ACT_ERRNO(EPERM)
    if not context:
        raise RuntimeError('cannot initialize isolation')
    for name in (b'brk', b'mmap', b'munmap', b'mremap', b'madvise', b'futex',
                 b'clock_gettime', b'rt_sigreturn', b'exit', b'exit_group'):
        number = lib.seccomp_syscall_resolve_name(name)
        if number < 0 or lib.seccomp_rule_add(context, 0x7fff0000, number, 0) != 0:
            raise RuntimeError('cannot install allow-list')
    if lib.seccomp_load(context) != 0:
        raise RuntimeError('cannot load isolation')


def _child():
    # Recheck the dataset instead of accepting arbitrary test code over stdin.
    import typing
    row = _rows(sys.argv[1])[sys.argv[2]]
    answer = sys.stdin.buffer.read(_MAX + 1).decode('utf-8')
    try:
        _isolate()
    except Exception:
        return 47
    # All parsing, compilation and execution of the answer occurs after isolation.
    if not _valid(answer):
        return 43
    try:
        prefix = ast.parse(row['prompt'])
        tree = ast.parse(row['prompt'] + answer)
        function = tree.body[-1]
        if (len(tree.body) != len(prefix.body) or not isinstance(function, ast.FunctionDef)
                or function.name != row['entry_point'] or len(function.body) < 2):
            return 43
        if not _allowed(function):
            return 46
        # The only module-level imports in these prompts supply typing.List and Tuple.
        program = compile(ast.Module(body=[function], type_ignores=[]), '<answer>', 'exec')
    except (SyntaxError, ValueError, RecursionError, OverflowError):
        return 42
    harness = {}
    exec(compile(row['test'], '<original tests>', 'exec', optimize=0), harness)
    scope = {'__builtins__': {k: getattr(builtins, k) for k in _BUILTINS},
             'List': typing.List, 'Tuple': typing.Tuple}
    try:
        exec(program, scope)
        harness['check'](scope[row['entry_point']])
    except AssertionError:
        return 44
    except (MemoryError, RecursionError):
        return 48
    except BaseException:
        return 45
    return 41


def _valid(raw):
    return (type(raw) is str and 0 < len(raw) <= _MAX and bool(raw.strip())
            and '```' not in raw and '~~~' not in raw and len(raw.encode('utf-8')) <= _MAX)


def grade(path, task, raw):
    """Return PASS, FAIL or ERROR. No fallback execution if isolation fails."""
    try:
        dataset = Path(path).resolve()
        if type(task) is not str or task not in tasks(dataset):
            return dict(status='ERROR', reason='UNKNOWN_TASK')
    except (OSError, TypeError, ValueError, RuntimeError):
        return dict(status='ERROR', reason='INVALID_DATASET')
    try:
        if not _valid(raw):
            return dict(status='FAIL', reason='BODY_ONLY_REQUIRED')
        payload = raw.encode('utf-8')
    except UnicodeError:
        return dict(status='FAIL', reason='INVALID_UTF8')
    command = [sys.executable, '-I', '-S', '-B', str(Path(__file__).resolve()), str(dataset), task]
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
    status, reason = _RESULTS.get(code, _RESULTS[49])
    return dict(status=status, reason=reason)


if __name__ == '__main__':
    os._exit(_child())
