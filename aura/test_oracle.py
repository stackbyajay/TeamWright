"""Check submitted core tests against a reviewed, independent public reference.

The reference and the suite share a disposable interpreter. Neither should be
given secrets. This diagnoses mistakes, not deliberately falsified test code.
A PASS covers observed core methods only. The actual CLI and the full suite
must still pass separately on the proposed application.
"""
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from . import trial_sandbox
from .engineering import check_sources, unique_object


_RUN = """
import dis, json, sys, types, unittest
import core

# Avoid guessing at CLI behavior. A method invoking this stub is never credited.
class NoCLI(BaseException):
    pass

def main(*args, **kwargs):
    visits.add('cli')
    raise NoCLI()

cli = sys.modules['cli'] = types.ModuleType('cli')
cli.main = main
reference = core.build
if not callable(reference):
    raise TypeError()
control = sys.argv[1] == 'control'
visits = set()

def build(*args, **kwargs):
    visits.add('core')
    if not control:
        return reference(*args, **kwargs)

core.build = build

def difference(a, b, budget, depth=0):
    # Report just a bounded integer discrepancy. Do not return the operands'
    # full representations, exception messages or arbitrary user data.
    budget[0] -= 1
    if depth > 6 or type(a) is not type(b):
        return
    if type(a) is int and a != b and max(abs(a), abs(b)) < 10**19:
        return [a, b]
    if type(a) in (dict, list):
        for k in (a if type(a) is dict else range(min(len(a), len(b)))):
            if budget[0] <= 0:
                return
            if type(a) is list or k in b:
                pair = difference(a[k], b[k], budget, depth + 1)
                if pair:
                    return pair

equal = unittest.TestCase.assertEqual
def compare(self, first, second, msg=None):
    try:
        return equal(self, first, second, msg)
    except AssertionError as error:
        error.operands = difference(first, second, [256])
        raise

unittest.TestCase.assertEqual = compare

def observe_assertions(frame, event, arg):
    if (event == 'call' and frame.f_globals.get('__name__') == 'unittest.case'
            and frame.f_code.co_name.startswith('assert')):
        visits.add('assert')

def observe_branch(frame, event, arg):
    # A bare assert can be inside an unvisited branch. Require the executed
    # conditional jump guarding LOAD_ASSERTION_ERROR in the actual method.
    if frame.f_code is method_code:
        frame.f_trace_opcodes = True
        if event == 'opcode' and frame.f_lasti in branches:
            visits.add('assert')
        return observe_branch

class Observations(unittest.TestResult):
    def startTest(self, test):
        global method_code, branches
        super().startTest(test)
        visits.clear()
        self.state = 'unknown'
        self.pair = None
        method_code = getattr(test, test._testMethodName).__code__
        ops = list(dis.get_instructions(method_code))
        branches = {op.offset for op, nxt in zip(ops, ops[1:])
                    if 'JUMP' in op.opname and nxt.opname == 'LOAD_ASSERTION_ERROR'}
        if branches:
            # CPython 3.12 enables opcode monitoring when the trace is installed.
            sys._getframe().f_trace_opcodes = True
            sys.settrace(observe_branch)
        sys.setprofile(observe_assertions)

    def addSuccess(self, test):
        self.state = 'ok'

    def addFailure(self, test, err):
        if self.state not in ('error', 'failed'):
            self.state = 'failed'
            self.pair = getattr(err[1], 'operands', None)

    def addError(self, test, err):
        if err[0] is not NoCLI and not control:
            super().addError(test, err)
        self.state = 'error'

    def addSubTest(self, test, subtest, err):
        if err:
            if issubclass(err[0], AssertionError):
                self.addFailure(test, err)
            else:
                self.addError(test, err)

    def stopTest(self, test):
        sys.setprofile(None)
        sys.settrace(None)
        method = getattr(test, test._testMethodName)
        if 'cli' in visits:
            mixed = 'core' in visits or 'build' in method.__code__.co_names
            self.state = 'unknown' if mixed or self.state == 'failed' else 'cli'
        elif 'core' not in visits:
            self.state = 'unknown'
        elif self.state == 'ok' and 'assert' not in visits:
            self.state = 'unknown'
        rows.append([test.id(), self.state, self.pair])
        super().stopTest(test)

import test_delivery
rows = []
suite = unittest.defaultTestLoader.loadTestsFromModule(test_delivery)
expected = suite.countTestCases()
result = Observations()
suite.run(result)
if (expected != len(rows) or result.errors or result.skipped or result.expectedFailures
        or result.unexpectedSuccesses or core.build is not build):
    raise ValueError()
print(json.dumps(rows))
"""


def _observe(tests, reference, mode):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        (root / 'core.py').write_bytes(reference.encode())
        (root / 'test_delivery.py').write_bytes(tests.encode())
        rc, output, error = trial_sandbox.run(root, ['-c', _RUN, mode])
    if rc or error:
        raise ValueError('incomplete isolated run')
    rows = json.loads(output, object_pairs_hook=unique_object)
    observed = {}
    if type(rows) is not list or len(rows) > 256:
        raise ValueError('invalid observation count')
    for method, status, pair in rows:
        if (not re.fullmatch(r'test_delivery\.\w+\.test\w*', method) or method in observed
                or status not in ('unknown', 'failed', 'ok', 'error', 'cli')
                or (pair is not None and not (type(pair) is list and len(pair) == 2
                       and all(type(x) is int and abs(x) < 10**19 for x in pair)))):
            raise ValueError('invalid observation')
        observed[method] = (status, pair)
    return observed


def audit(tests: str, reference: str) -> dict:
    """Replay a frozen unittest suite twice and check dependence on core.build."""
    report = dict(status='UNVERIFIED', repeatable=False, passed=[], conflicts=[],
                  excluded=[], reason='incomplete isolated replay')
    if type(tests) is not str or type(reference) is not str:
        return dict(report, status='INVALID', reason='expected two source strings')
    try:
        check_sources({'test_delivery.py': tests, 'core.py': reference})
    except ValueError:
        return dict(report, status='INVALID', reason='empty or oversized source')

    try:
        first = _observe(tests, reference, 'reference')
        if first != _observe(tests, reference, 'reference'):
            return dict(report, reason='unstable reference outcomes')
        control = _observe(tests, reference, 'control')
    except (TypeError, ValueError, RecursionError, OSError):
        return report
    if first.keys() != control.keys():
        return dict(report, reason='changed method inventory')
    report['repeatable'] = True
    unclear = []
    for method, (status, pair) in sorted(first.items()):
        other = control[method][0]
        if status == other == 'cli':
            report['excluded'].append(method)
        elif status == 'failed':
            detail = f'assertion operands {pair[0]} and {pair[1]}' if pair else 'assertion failed'
            report['conflicts'].append(dict(method=method, detail=detail))
        elif status == 'ok' and other in ('failed', 'error'):
            report['passed'].append(method)
        else:
            unclear.append(method)
    if unclear:
        return dict(report, reason='inconclusive method: ' + unclear[0])
    if report['conflicts']:
        return dict(report, status='CONFLICT', reason='assertion disagrees with reference')
    if not report['passed']:
        return dict(report, reason='no observed core coverage')
    return dict(report, status='PASS', reason='reference agrees with observed core checks')
