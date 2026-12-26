"""Measure one independently inspected source on a trusted POSIX host.

The reviewed hash must come from a separate source inspection. The shape
check cannot establish safety, correctness or complexity. Tests run with
the operator's privileges. Never run untrusted code or give the report
to an engineer. Exit zero means the measurement completed, even on failures.
"""
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
from types import CodeType


HERE = Path(__file__).resolve()
QA = HERE.parents[2] / 'trace-study/qa'
HARNESS = '9c28493265b432929bd8e017f1297a44f0af1882080eb123337ae5febd85d909'
FROZEN = 'ece88655b1c0ff1790c1aeaef8512f550796fe7fd55c2831ec472d079f0d832b'
ENTRY = {'pcm': 'packetize', 'framing': 'decode', 'loadcurve': 'loadcurve'}

# Restrict the small, inspected computational vocabulary used in this study.
# A nested comprehension has its own code object on some Python versions.
NAMES = set("""
    ValueError TypeError OverflowError IndexError Exception
    all any abs bool bytes bytearray dict divmod enumerate filter int isinstance
    iter len list map max memoryview min next range reversed set sorted str sum
    tuple type zip
    add append clear copy count extend from_bytes get index insert items join
    keys pop remove reverse setdefault sort update values
""".split())


def check_names(code):
    if not set(code.co_names) <= NAMES:
        raise ValueError('unexpected global or method in proposal')
    for item in code.co_consts:
        if isinstance(item, CodeType):
            check_names(item)


def preflight(task, source):
    """Compile without importing the proposal. Keep the independent human review."""
    tree = ast.parse(source, filename='<proposal>')
    code = compile(tree, '<proposal>', 'exec')
    body = tree.body[1:] if ast.get_docstring(tree) is not None else tree.body
    if len(body) != 1 or not isinstance(body[0], ast.FunctionDef) or body[0].name != ENTRY[task]:
        raise ValueError('expected a single named function')
    fn = body[0]
    args = fn.args
    if (fn.decorator_list or fn.returns or getattr(fn, 'type_params', ())
            or args.vararg or args.kwarg or args.kwonlyargs
            or any(a.annotation for a in args.posonlyargs + args.args)
            or any(not isinstance(value, ast.Constant) for value in args.defaults)):
        raise ValueError('expected plain parameters and literal defaults')
    forbidden = (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef,
                 ast.AsyncFunctionDef, ast.Yield, ast.YieldFrom)
    if any(isinstance(node, forbidden) or (isinstance(node, ast.FunctionDef) and node is not fn)
           for node in ast.walk(fn)):
        raise ValueError('expected only local computation')
    for item in code.co_consts:
        if isinstance(item, CodeType):
            check_names(item)


def pinned(path, expected):
    data = path.read_bytes()
    if sha256(data).hexdigest() != expected:
        raise ValueError('unexpected bytes for ' + path.name)
    return data


def measure(task, candidate, reviewed):
    if not candidate.is_file():
        raise ValueError('need one independently reviewed file')
    source = pinned(candidate, reviewed)
    adapter = sha256(HERE.read_bytes()).hexdigest()
    lock = json.loads(pinned(QA / 'frozen.json', FROZEN))[task]
    path = QA / 'independent.py'
    # Load only the pinned verifier bytes. Candidate execution stays in its
    # nine isolated subprocesses (three suites each for both controls and source).
    runner = {'__file__': str(path), '__name__': 'independent'}
    exec(compile(pinned(path, HARNESS), str(path), 'exec'), runner)
    _, _, _, starter, reference = runner['TASKS'][task]
    controls = {label: dict(source_sha256=lock['files'][name], cases_sha256=lock[label])
                for label, name in [('starter', starter), ('reference', reference)]}
    # Two historical controls use imports. Preserve the exact inspected bytes.
    if reviewed not in {row['source_sha256'] for row in controls.values()}:
        preflight(task, source)
    report = runner['measure'](task, source, reviewed)
    if report['verifier_sha256'] != HARNESS or report['frozen_sha256'] != FROZEN:
        raise ValueError('independent verifier changed')
    pinned(candidate, reviewed)
    pinned(HERE, adapter)
    return dict(report, adapter_sha256=adapter, controls=controls)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument('--task', choices=ENTRY, required=True)
    parser.add_argument('--candidate', type=Path, required=True)
    parser.add_argument('--reviewed-sha256', required=True)
    parser.add_argument('--out', type=Path, required=True, help='new private QA JSON file')
    args = parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError('output already exists')
        os.umask(0o077)
        # The frozen harness caps Linux address space per process. On other
        # POSIX systems, inherit a data-segment limit (not total address space).
        if not sys.platform.startswith('linux'):
            resource.setrlimit(resource.RLIMIT_DATA, (256 << 20, 256 << 20))
        report = measure(args.task, args.candidate, args.reviewed_sha256)
        with args.out.open('x', encoding='utf-8') as out:
            json.dump(report, out, sort_keys=True, indent=2)
            out.write('\n')
    except subprocess.TimeoutExpired:
        parser.error('suite timed out')
    except SyntaxError:
        parser.error('invalid Python proposal')
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == '__main__':
    main()
