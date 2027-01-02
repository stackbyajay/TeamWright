"""Reproduce a public diagnosis and hold incomplete paired deliveries."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from . import context_budget, delivery_repair, paired_delivery, test_oracle, trial_sandbox
from .engineering import digest, require, unique_object


# Recommended input ceilings include the 1,024 byte allowance.
LIMITS = {'draft': 6144, 'test': 11264, 'final': 17408}


_SUITE = """
import json, sys, unittest
import core, cli, test_delivery
calls = set()
def track(frame, event, arg):
    if event == 'call':
        if frame.f_code is core.build.__code__:
            calls.add('build')
        if frame.f_code is cli.main.__code__:
            calls.add('main')
class TestResult(unittest.TestResult):
    def addSuccess(self, test):
        passed.append(test.id())
    def startTest(self, test):
        super().startTest(test)
        attempted.append(test.id())
passed = []
attempted = []
suite = unittest.defaultTestLoader.loadTestsFromModule(test_delivery)
expected = suite.countTestCases()
sys.setprofile(track)
result = suite.run(TestResult())
sys.setprofile(None)
if (result.skipped or result.expectedFailures or result.unexpectedSuccesses
        or expected != len(attempted) or calls != {'build', 'main'}):
    raise ValueError()
print(json.dumps([sorted(attempted), sorted(passed), result.wasSuccessful()]))
"""


def _suite(files):
    with TemporaryDirectory() as tmp:
        home = Path(tmp)
        for key, name in [('core', 'core.py'), ('cli', 'cli.py'),
                          ('tests', 'test_delivery.py'), ('readme', 'README.md')]:
            (home / name).write_bytes(files[key].encode())
        status, out, _ = trial_sandbox.run(home, ['-c', _SUITE])
    require(status == 0, 'incomplete submitted suite')
    ids, passed, success = json.loads(out, object_pairs_hook=unique_object)
    require(type(ids) is list and len(ids) >= 3 and all(type(k) is str for k in ids)
            and ids == sorted(set(ids)) and type(passed) is list
            and passed == sorted(set(passed)) and set(passed) <= set(ids)
            and success is (passed == ids), 'invalid test evidence')
    return ids, passed


def review(brief, arm, prior, reference, cases, *, trusted):
    """Keep answers immutable and return a separate, review-only proposal.

    The caller supplies the original stage history and public examples, and an
    independently reviewed reference. No provider or private grader is invoked.
    """
    require(trusted is True, 'explicit review of the reference and inputs required')
    require(type(prior) is dict and set(prior) == set(paired_delivery.STAGES),
            'need the original three stages')
    report = dict(status='HOLD', arm=arm, original=digest(prior), reference=digest(reference),
                  examples=digest(cases), handoffs=[], provider_calls=0)
    try:
        seen = {}
        for stage in paired_delivery.STAGES:
            row = context_budget.plan(brief, arm, stage, seen, limit=LIMITS[stage])
            report['handoffs'].append({k: v for k, v in row.items() if k != 'payload'})
            if row['status'] != 'READY':
                return dict(report, reason=row['status']), None
            if stage != 'final':
                seen[stage] = paired_delivery.validate(stage, prior[stage])
        files, edits = delivery_repair.restore_draft(prior)
        report['restored'] = edits
        oracle = test_oracle.audit(files['tests'], reference)
        report['oracle'] = oracle
        if oracle['status'] != 'PASS':
            return dict(report, reason='TEST_' + oracle['status']), None
        report['phase'] = 'TEST_SUITE_INCOMPLETE'
        snapshot = _suite(files)
        ids, passed = snapshot
        require(snapshot == _suite(files) and ids == sorted(oracle['passed'] + oracle['excluded']),
                'unstable suite or differing test inventory')
        report['baseline_passed'] = passed
        report['phase'] = 'PROBES_INCOMPLETE'
        proposed, evidence = delivery_repair.repair_json(files, cases)
        report['diagnosis'] = evidence
        require(proposed['tests'] == prior['test']['tests'], 'changed test suite')
        report['phase'] = 'TEST_SUITE_INCOMPLETE'
        require((ids, ids) == _suite(proposed) == _suite(proposed),
                'test inventory changed or tests failed')
        report['methods'] = ids
        report['phase'] = 'REVIEW_INSTRUCTIONS'
        readme = proposed['readme']
        require(re.search(r'\bpython(?:3(?:\.12)?)?\s+cli\.py\s+\S+\s+\S+', readme)
                and re.search(r'\bpython(?:3(?:\.12)?)?\s+-m\s+unittest\b', readme)
                and not ('\\n' in readme and '\n' not in readme),
                'review the usage and test commands')
        require(digest(prior) == report['original'], 'input changed during review')
        del report['phase']
        return dict(report, status='READY_FOR_REVIEW', candidate=digest(proposed)), proposed
    except (ValueError, OSError, RecursionError, SyntaxError, OverflowError, TypeError):
        # Do not expose raw exceptions, worker output or machine paths in reports.
        reason = report.pop('phase', 'INVALID_SUBMISSION')
        return dict(report, reason=reason), None
