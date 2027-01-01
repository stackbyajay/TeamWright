"""Offline grading of a manually inspected v0.8.13 solve function.

The operator inspects the exact UTF-8 bytes before supplying their SHA-256.
A matching digest binds that choice; it cannot authenticate who inspected it.
Only use in a disposable, credential-free Linux workspace with trusted grader
code, Python 3.11+ and libseccomp.so.2. No provider or retry path exists here.
"""
import ast
import builtins
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from . import oracles813
from .assignments813 import public_tasks
from .engineering import require, unique_object


_STARTERS = {t['id']: t['starter'] for t in public_tasks()}
_MAX_BYTES = 8192
_MAX_NODES = 512
_CPU, _WALL, _MEMORY = 15, 30, 256 * 1024**2
_FUNCTIONS = {name: getattr(builtins, name) for name in (
    'abs all any bin bool dict divmod enumerate filter format frozenset int len '
    'list map max min range reversed round set sorted str sum tuple zip'
).split()}
_METHODS = frozenset((
    'add append bit_count bit_length clear copy count discard extend get index '
    'insert items join keys pop remove reverse setdefault sort update values zfill'
).split())
_ALLOWED = (
    ast.Assign, ast.AugAssign, ast.For, ast.While, ast.If, ast.Expr, ast.Return,
    ast.Break, ast.Continue, ast.Pass, ast.Load, ast.Store, ast.Name, ast.Constant,
    ast.Call, ast.keyword, ast.Attribute, ast.IfExp, ast.BinOp, ast.UnaryOp,
    ast.Compare, ast.BoolOp, ast.Subscript, ast.Slice, ast.Starred,
    ast.List, ast.Tuple, ast.Dict, ast.Set, ast.ListComp, ast.GeneratorExp,
    ast.SetComp, ast.DictComp, ast.comprehension, ast.JoinedStr, ast.FormattedValue,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
    ast.Is, ast.IsNot, ast.And, ast.Or, ast.Not, ast.Add, ast.Sub, ast.Mult,
    ast.FloorDiv, ast.Div, ast.Mod, ast.Pow, ast.USub, ast.UAdd, ast.Invert,
    ast.BitAnd, ast.BitOr, ast.BitXor, ast.LShift, ast.RShift,
)


def _parse(task_id, source):
    """Admit only a single function in the small exercise language."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, RecursionError, ValueError, OverflowError) as exc:
        raise ValueError('invalid Python source') from exc
    require(len(tree.body) == 1 and type(tree.body[0]) is ast.FunctionDef,
            'only one solve function is permitted')
    fn = tree.body[0]
    signature = ast.parse(_STARTERS[task_id]).body[0].args
    require(fn.name == 'solve' and ast.dump(fn.args) == ast.dump(signature)
            and not fn.decorator_list and fn.returns is None and not getattr(fn, 'type_params', ()),
            'retain the exact solve signature without decorators or annotations')
    nodes = [n for statement in fn.body for n in ast.walk(statement)]
    require(len(nodes) <= _MAX_NODES and all(isinstance(n, _ALLOWED) for n in nodes),
            'unsupported syntax or function size')
    callees = {n.func for n in nodes if type(n) is ast.Call}
    for n in nodes:
        if type(n) is ast.Name:
            require(not n.id.startswith('__') and n.id != 'solve', 'forbidden name')
        elif type(n) is ast.Call:
            require((type(n.func) is ast.Name and n.func.id in _FUNCTIONS)
                    or type(n.func) is ast.Attribute, 'unsupported call')
        elif type(n) is ast.Attribute:
            require(n in callees and n.attr in _METHODS, 'unsupported method or attribute')
        elif type(n) is ast.keyword:
            require(n.arg in ('reverse', 'key', 'default', 'start', 'strict', 'base'),
                    'unsupported keyword')
        elif type(n) is ast.comprehension:
            require(not n.is_async, 'asynchronous comprehension')
        elif type(n) is ast.Constant:
            require(n.value is None or type(n.value) in (str, bool)
                    or (type(n.value) is int and n.value.bit_length() <= 256),
                    'unsupported literal')
    return tree


def _limits():
    import resource
    for kind, limit in ((resource.RLIMIT_CPU, _CPU), (resource.RLIMIT_AS, _MEMORY),
                        (resource.RLIMIT_CORE, 0), (resource.RLIMIT_FSIZE, 0)):
        old = resource.getrlimit(kind)
        bound = min([limit] + [x for x in old if x != resource.RLIM_INFINITY])
        resource.setrlimit(kind, (bound, bound))


def _isolate():
    """Default-deny new system calls after trusted imports, before executing solve."""
    import ctypes as c
    import errno
    import socket

    lib = c.CDLL('libseccomp.so.2')
    lib.seccomp_init.argtypes = (c.c_uint32,)
    lib.seccomp_init.restype = c.c_void_p
    lib.seccomp_syscall_resolve_name.argtypes = (c.c_char_p,)
    lib.seccomp_rule_add.argtypes = (c.c_void_p, c.c_uint32, c.c_int, c.c_uint)
    lib.seccomp_load.argtypes = (c.c_void_p,)
    lib.seccomp_release.argtypes = (c.c_void_p,)
    lib.seccomp_release.restype = None
    deny = 0x00050000 | errno.EPERM  # SCMP_ACT_ERRNO(EPERM)
    allow = 0x7fff0000             # SCMP_ACT_ALLOW
    ctx = lib.seccomp_init(deny)
    require(ctx, 'seccomp unavailable')
    try:
        # No open, read, socket, process creation, exec or io_uring. Only stdout
        # and stderr are writable. Both are private pipes or the null device.
        for name in (b'write brk mmap munmap mremap mprotect madvise futex '
                     b'rt_sigreturn clock_gettime exit exit_group').split():
            num = lib.seccomp_syscall_resolve_name(name)
            require(num >= 0 and lib.seccomp_rule_add(ctx, allow, num, 0) == 0,
                    'seccomp rule installation failed')
        require(lib.seccomp_load(ctx) == 0, 'seccomp load failed')
    finally:
        lib.seccomp_release(ctx)
    try:
        sock = socket.socket()
    except PermissionError:
        pass
    else:
        sock.close()
        raise ValueError('socket restriction unavailable')
    try:
        fd = os.open(os.devnull, os.O_RDONLY)
    except PermissionError:
        pass
    else:
        os.close(fd)
        raise ValueError('file restriction unavailable')


def _child(task_id, inspected):
    """Child errors carry a stage code only. Never echo submitted text."""
    try:
        require(sys.flags.isolated and sys.flags.no_site, 'isolated interpreter required')
        _limits()
        raw = sys.stdin.buffer.read(_MAX_BYTES + 1)
        require(0 < len(raw) <= _MAX_BYTES and sha256(raw).hexdigest() == inspected,
                'inspected bytes changed')
        tree = _parse(task_id, raw.decode('utf-8'))
        code = compile(tree, '<inspected solve>', 'exec', dont_inherit=True)
    except Exception:
        raise SystemExit(65) from None
    try:
        _isolate()
    except Exception:
        raise SystemExit(66) from None
    env = {'__builtins__': dict(_FUNCTIONS)}
    exec(code, env)
    result = oracles813.compare(task_id, env['solve'])
    print(json.dumps(dict(source=inspected, result=result), sort_keys=True, allow_nan=False))


def _checked(task_id, inspected, data):
    require(type(data) is bytes and 0 < len(data) <= 4096, 'missing or oversized measurement')
    envelope = json.loads(data, object_pairs_hook=unique_object)
    require(type(envelope) is dict and set(envelope) == {'source', 'result'}
            and envelope['source'] == inspected, 'wrong source in measurement')
    row = envelope['result']
    base = next(item for item in oracles813.audit() if item['id'] == task_id)
    fields = {'candidate_passes', 'candidate_failures', 'controls_passed', 'fixed', 'regressions'}
    require(type(row) is dict and set(row) == set(base) | fields | {'status'}
            and all(type(row[k]) is type(v) and row[k] == v for k,v in base.items())
            and all(type(row[k]) is int and row[k] >= 0 for k in fields),
            'invalid measurement or changed baseline')
    require(row['candidate_passes'] + row['candidate_failures'] == base['total']
            and row['fixed'] <= base['original_failures']
            and row['regressions'] <= base['original_passes']
            and row['candidate_failures'] == base['original_failures'] - row['fixed'] + row['regressions']
            and row['controls_passed'] <= base['independent_controls'], 'inconsistent measurement')
    passed = row['candidate_failures'] == 0 and row['controls_passed'] == base['independent_controls']
    require(row['status'] == ('PASS' if passed else 'FAIL'), 'unjustified verdict')
    return row


def verify(task_id, source, inspected_sha256):
    """Return compare() counts, including a real FAIL. Raise ValueError on missing evidence."""
    require(sys.platform == 'linux', 'Linux with libseccomp required')
    require(type(task_id) is str and task_id in _STARTERS, 'unknown qualification task')
    require(type(source) is str and 0 < len(source) <= _MAX_BYTES, 'invalid source size')
    data = source.encode('utf-8')
    require(len(data) <= _MAX_BYTES and type(inspected_sha256) is str
            and sha256(data).hexdigest() == inspected_sha256, 'inspect exact source bytes first')
    entry = ('import sys; sys.path.insert(0,sys.argv[1]); '
             'from aura.verify813 import _child; _child(*sys.argv[2:])')
    args = [sys.executable, '-IBS', '-c', entry, str(Path(__file__).resolve().parents[1]),
            task_id, inspected_sha256]
    try:
        with tempfile.TemporaryDirectory(prefix='tw813-verify-') as cwd:
            done = subprocess.run(args, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                  cwd=cwd, close_fds=True, env={'PATH':os.defpath}, timeout=_WALL)
    except subprocess.TimeoutExpired as exc:
        raise ValueError('solver exceeded wall limit') from exc
    except OSError as exc:
        raise ValueError('verification process unavailable') from exc
    require(done.returncode != 65, 'solver syntax, signature, digest or limits rejected')
    require(done.returncode != 66, 'verification isolation unavailable')
    require(done.returncode == 0, 'bounded comparison failed')
    return _checked(task_id, inspected_sha256, done.stdout)
