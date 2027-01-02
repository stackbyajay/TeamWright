"""Repeatable per-test outcomes and coverage for trusted, local unittest exercises.

Each observation runs inside trial_sandbox. Tests share an interpreter with
the application, so the observations do not authenticate hostile code.
"""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import warnings

from . import trial_sandbox
from .engineering import MAX_BYTES, unique_object


_TARGETS = ('core.py', 'pipeline.py')
_FILES = {*_TARGETS, 'cli.py', 'README.md'}
_SOLUTION = ('solution.py',)

_RUN = """
import contextlib, dis, importlib, inspect, io, json, os, sys, unittest

targets = {os.path.abspath(name): name for name in sys.argv[2:]}
single = len(targets) == 1
del sys.argv[2:]
source = os.path.abspath(sys.argv[1] + '.py')
contexts = {'assertRaises', 'assertRaisesRegex', 'assertWarns', 'assertWarnsRegex',
            'assertLogs', 'assertNoLogs'}
branches = {}
rows = {}

def assertion_guards(code):
    # The jump before "assert False" can be an enclosing if statement.
    # Only count guards whose source position is within the assertion.
    ops = list(dis.get_instructions(code))
    spans = [op.positions for op in ops if op.opname == 'LOAD_ASSERTION_ERROR']
    return {op.offset for op in ops if 'JUMP' in op.opname and any(
        (p.lineno, p.col_offset) <= (op.positions.lineno, op.positions.col_offset)
        < (p.end_lineno, p.end_col_offset) for p in spans)}

def observe(frame, event, arg):
    code = frame.f_code
    if code.co_filename in targets:
        if event == 'line':
            result.lines[targets[code.co_filename]].add(frame.f_lineno)
        return observe
    if code is result.method and event in ('call', 'return'):
        result.in_method = event == 'call'
    if not result.in_method:
        return
    if event == 'call' and frame.f_globals.get('__name__') in ('unittest.case', 'unittest._log'):
        # A context-producing method alone performs no assertion.
        if ((code.co_name.startswith('assert') and code.co_name not in contexts)
                or (code.co_name == '__exit__' and type(frame.f_locals.get('self')).__name__
                    in ('_AssertRaisesContext', '_AssertWarnsContext', '_AssertLogsContext'))):
            result.checked = True
    if code.co_filename == source:
        if event == 'call':
            # As in test_oracle, count a bare assert only if its guard runs.
            if code not in branches:
                branches[code] = assertion_guards(code)
            # CPython 3.13 needs a local trace before enabling opcode events.
            frame.f_trace = observe
            frame.f_trace_opcodes = bool(branches[code])
        if event == 'opcode' and frame.f_lasti in branches[code]:
            result.checked = True
        return observe

class Measurement(unittest.TestResult):
    def startTest(self, test):
        super().startTest(test)
        method = getattr(test, test._testMethodName)
        if (inspect.isgeneratorfunction(method) or inspect.iscoroutinefunction(method)
                or inspect.isasyncgenfunction(method) or test.id() in rows):
            raise ValueError()
        self.method = method.__code__
        self.lines = {name: set() for name in targets.values()}
        self.checked = self.in_method = False
        self.passed = None
        # CPython 3.12 checks this flag when installing the trace function.
        sys._getframe().f_trace_opcodes = True
        sys.settrace(observe)

    def addSuccess(self, test):
        if self.passed is not None or not self.checked or not any(self.lines.values()):
            raise ValueError()
        self.passed = True

    def addFailure(self, test, err):
        if not isinstance(test, unittest.TestCase):
            raise ValueError()  # class or module fixture failure
        if strict_failure:
            tb = err[2]
            while tb is not None and tb.tb_frame.f_code is not self.method:
                tb = tb.tb_next
            if (tb is None or not issubclass(err[0], AssertionError)
                    or not self.checked or not any(self.lines.values())):
                raise ValueError()
        self.passed = False

    addError = addFailure

    def addSubTest(self, test, subtest, err):
        if err is not None:
            self.addFailure(test, err)

    def stopTest(self, test):
        active = sys.gettrace()
        sys.settrace(None)
        if active is not observe or self.passed is None:
            raise ValueError()
        rows[test.id()] = self.passed if single else dict(
            passed=self.passed, lines={k:sorted(v) for k,v in self.lines.items()})
        super().stopTest(test)

with contextlib.redirect_stdout(io.StringIO()):
    if single:
        # A broken solution is not a suite of failed tests, even for lazy imports.
        importlib.import_module('solution')
    module = importlib.import_module(sys.argv[1])
    loader = unittest.TestLoader()
    suite = loader.loadTestsFromModule(module)
    expected = suite.countTestCases()
    result = Measurement()
    suite.run(result)
    if (loader.errors or result.skipped or result.expectedFailures or result.unexpectedSuccesses
            or not 0 < expected == result.testsRun == len(rows) <= 256):
        raise ValueError()
print(json.dumps(rows, separators=(',', ':')))
"""


def _inventory(suite, module):
    """Require ordinary, explicitly declared methods before unittest discovery."""
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        tree = ast.parse(suite)
    classes = set()
    ids = set()
    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        if cls.name in classes:
            raise ValueError()
        classes.add(cls.name)
        for method in cls.body:
            if isinstance(method, ast.FunctionDef) and method.name.startswith('test'):
                ids.add(f'{module}.{cls.name}.{method.name}')
    # Catch shadowed definitions, free functions, async and conditional tests.
    declared = sum(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                   and n.name.startswith('test') for n in ast.walk(tree))
    if not 0 < declared == len(ids) <= 256:
        raise ValueError()
    return ids


def _observe(files, module, ids, targets, strict_failure=False):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        for name, body in files.items():
            (root / name).write_bytes(body.encode())
        script = f'strict_failure = {strict_failure!r}\n' + _RUN
        status, out, err = trial_sandbox.run(root, ['-c', script, module, *targets])
    if type(status) is not int or status or err != '' or type(out) is not str or len(out) >= 65536:
        raise ValueError()
    rows = json.loads(out, object_pairs_hook=unique_object)
    if type(rows) is not dict or rows.keys() != ids:
        raise ValueError()
    if targets == _SOLUTION:
        if any(type(passed) is not bool for passed in rows.values()):
            raise ValueError()
        return rows
    limits = {name: len(files[name].splitlines()) for name in targets}
    for row in rows.values():
        if (type(row) is not dict or row.keys() != {'passed', 'lines'}
                or type(row['passed']) is not bool or type(row['lines']) is not dict
                or row['lines'].keys() != limits.keys()):
            raise ValueError()
        for name, hits in row['lines'].items():
            if (type(hits) is not list or len(hits) > limits[name]
                    or any(type(n) is not int or not 1 <= n <= limits[name] for n in hits)
                    or hits != sorted(set(hits))):
                raise ValueError()
        if row['passed'] and not any(row['lines'].values()):
            raise ValueError()
    return rows


def _trace(files, suite, private, targets, *, probe=False, strict_failure=False):
    try:
        expected = _FILES if targets == _TARGETS else set(targets)
        if (type(files) is not dict or files.keys() != expected or type(private) is not bool
                or any(type(name) is not str for name in files)):
            raise ValueError()
        module = 'test_probe' if probe else ('test_hidden' if private else 'test_public')
        sources = {**files, module + '.py': suite}
        for body in sources.values():
            if (type(body) is not str or len(body) > MAX_BYTES or not body.strip()
                    or '\x00' in body or len(body.encode()) > MAX_BYTES):
                raise ValueError()
        ids = _inventory(suite, module)
        if probe and len(ids) > 8:
            raise ValueError()
        rows = _observe(sources, module, ids, targets, strict_failure)
        if rows == _observe(sources, module, ids, targets, strict_failure):
            return dict(sorted(rows.items()))
    except (OSError, SyntaxError, ValueError, TypeError, RuntimeError, OverflowError):
        pass
    raise ValueError('incomplete or inconsistent isolated trace')


def trace(files: dict[str, str], suite: str, *, private=False) -> dict:
    """Return each test's outcome and sorted core/pipeline line numbers.

    Passing tests must execute both tracked code and an assertion. Errors
    and failed assertions are negative outcomes. Incomplete or inconsistent
    measurements raise ValueError without forwarding diagnostics or source.
    """
    return _trace(files, suite, private, _TARGETS)


def trace_solution(source: str, suite: str) -> dict[str, bool]:
    """Replay test_hidden.py against solution.py and return outcomes by full ID.

    Passes require solution execution and an assertion. Test failures and errors
    return False. Import failures, incomplete runs and unstable outcomes raise
    ValueError without forwarding diagnostics or source.
    """
    return _trace({'solution.py': source}, suite, True, _SOLUTION)


def trace_probe(source: str, suite: str, *, control=False) -> dict[str, bool]:
    """A reviewer must exercise the draft. A test harness error is not a finding."""
    # An error running against a control invalidates the probe. An error on
    # the draft cannot establish a reproducible assertion failure.
    return _trace({'solution.py': source}, suite, True, _SOLUTION, probe=True,
                  strict_failure=not control)
