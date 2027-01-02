"""Check a pinned v0.8.36 checkout without invoking the Linux execution backend.

This is a test of trusted portable code. A successful run never qualifies
isolated candidate execution or the complete product.
"""
import argparse
from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]
if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
from tools.validate_host import Successes, checkout, require, sha

BASE = (2664, '09092a9da002c83e825fcc3e04bec2eab358379293470fda5f66fd70c10e945a')
PORTABLE = (194, '12fd7fe8f801913a71c2af1837e13ff9f69d1cf8aa63c9f851b1b97bfbecebd0')
SELECT = (
    'test_review_study.ReviewStudy', 'test_review_match',
    'test_trace_solution.TraceSolutionTests.test_no_execution_of_invalid_inputs',
    'test_trace_solution.TraceSolutionTests.test_unstable_missing_malformed_and_failed_replays_rejected',
    'test_decisions', 'test_hosted_profiles', 'test_requirements_plan',
    'test_requirement_reader', 'test_evidence_review.Decision', 'test_brief',
    'test_context_budget', 'test_estimate', 'test_paired_budget',
    'test_coach_plan', 'test_review_plan52', 'test_protocol813', 'test_pcm_trace80',
    'test_meter_brief', 'test_hierarchy', 'test_design', 'test_design_goal',
)
SELF = 'tests.test_mac_check.'
# The original four explicit class skips and seven other Linux-bound setups.
# The groups describe a prediction, never a reason to turn a failure into a pass.
GROUPS = (
    ('test_exercises51.IsolatedVerifier', 'test_grade55.RestrictedChecks',
     'test_handoff56.IsolatedChecks', 'test_human_eval50.IsolatedChecks'),
    ('test_trace62.TraceTests', 'test_state63.StateStudy'),
    ('test_dispatch813.Run', 'test_interrupt813.Interruption', 'test_journal813.Journal',
     'test_reconcile813.OfflineReview', 'test_signoff813.ReviewIntegrity'),
)


def methods(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from methods(item)
        else:
            yield item


def fingerprint(names):
    ordered = sorted(names)
    require(ordered and len(ordered) == len(set(ordered)), 'empty or duplicate inventory')
    return len(ordered), sha(''.join(n+'\n' for n in ordered).encode())


def check_inventory(names, subset):
    require(fingerprint(names) == BASE, 'original test inventory changed')
    require(fingerprint(subset) == PORTABLE and set(subset) <= set(names),
            'portable test selection changed')


def setup_groups(names):
    return [sum(n.startswith(tuple('tests.'+c+'.' for c in group)) for n in names)
            for group in GROUPS]


def complete(expected, result):
    return (result.wasSuccessful() and not result.skipped and not result.expectedFailures
            and len(expected) == result.testsRun == len(result.ids)
            and len(set(expected)) == len(expected) and sorted(expected) == sorted(result.ids))


def guard(event, args):
    # Catch accidental test I/O. This Python hook is not a security boundary.
    if event.startswith(('socket.', 'subprocess.', 'os.spawn', 'os.system', 'os.exec',
                         'os.fork', 'os.posix_spawn')):
        raise PermissionError('network and subprocesses disabled in portable tests')


def exercise():
    loader = unittest.TestLoader()
    all_tests = list(methods(loader.discover('tests', top_level_dir='.')))
    require(not loader.errors, 'discovery failed')
    original = [t.id() for t in all_tests if not t.id().startswith(SELF)]
    self_tests = [t for t in all_tests if t.id().startswith(SELF)]
    require(len(self_tests) == 10, 'missing runner controls or changed runner suite')
    targets = tuple('tests.'+s+'.' for s in SELECT)
    subset = [t for t in all_tests if (t.id()+'.').startswith(targets)]
    check_inventory(original, [t.id() for t in subset])
    active = subset + self_tests
    ids = [t.id() for t in active]
    result = unittest.TextTestRunner(stream=io.StringIO(), resultclass=Successes).run(
        unittest.TestSuite(active))
    ok = complete(ids, result)
    return dict(status='PORTABLE_PASS' if ok else 'PORTABLE_FAIL',
                full_qualification='NOT_TESTED', linux_isolation='NOT_TESTED',
                platform=platform.system(), machine=platform.machine(), python=platform.python_version(),
                original_discovered=len(original), original_sha256=BASE[1],
                portable_original=len(subset), original_not_run=len(original)-len(subset),
                controls=len(self_tests), selected=len(ids), started=result.testsRun,
                passed=len(result.ids), skipped=len(result.skipped), failures=len(result.failures),
                errors=len(result.errors), expected_failures=len(result.expectedFailures),
                unexpected_successes=len(result.unexpectedSuccesses),
                selected_sha256=fingerprint(ids)[1], unconfirmed=sorted(set(ids)-set(result.ids)),
                predicted_setup_groups=setup_groups(original))


def audited_guard(denied):
    def observe(event, args):
        try:
            guard(event, args)
        except PermissionError:
            denied.append(event)
            raise
    return observe


def isolated_tests():
    denied = []
    sys.addaudithook(audited_guard(denied))
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        data = exercise()
    data['blocked_events'] = sorted(set(denied))
    if denied:
        data['status'] = 'PORTABLE_FAIL'
    print(json.dumps(data, sort_keys=True))


def run(commit, tree):
    require(sys.platform in ('darwin','linux') and os.geteuid() != 0,
            'use a non-root macOS or Linux account')
    require(sys.version_info[:2] == (3, 12), 'this validation uses Python 3.12')
    with TemporaryDirectory(prefix='tw-portable-') as tmp:
        folder = Path(tmp).resolve()
        home, source = folder/'home', folder/'src'
        home.mkdir()
        env = dict(HOME=str(home), TMPDIR=str(folder), PATH='/usr/bin:/bin', LC_ALL='C')
        checkout(ROOT, source, commit, tree, env)
        code = ("import sys; sys.path.insert(0,'.'); "
                "from tools.mac_check import isolated_tests; isolated_tests()")
        raw = subprocess.check_output([sys.executable, '-IBS', '-X', 'utf8', '-c', code],
                                      cwd=source, stdin=subprocess.DEVNULL, env=env, timeout=180)
        return dict(json.loads(raw), commit=commit, tree=tree)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--commit', required=True)
    cli.add_argument('--tree', required=True)
    args = cli.parse_args()
    try:
        report = run(args.commit, args.tree)
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        hint = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        cli.exit(2, f'Portable check blocked ({hint}). Check pins, checkout and discovery.\n')
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0 if report['status'] == 'PORTABLE_PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
