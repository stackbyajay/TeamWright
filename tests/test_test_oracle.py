"""Public synthetic reference checks. No submissions or paid calls."""
import json
from textwrap import indent
import unittest
from unittest.mock import patch

from aura import test_oracle


def suite(body):
    return 'import unittest, core, cli\nclass Checks(unittest.TestCase):\n' + indent(body, '    ')


REFERENCE = """
def build(value):
    if value < 0:
        raise ValueError('negative')
    return value * 3
"""
GOOD = suite("""
def test_answer(self):
    self.assertEqual(core.build(5), 15)
""")


class Oracle(unittest.TestCase):
    def test_nested_measures_and_cli_exclusion(self):
        trusted = """
def build(records):
    ticks = sum(seconds * 1000 for seconds in records)
    return {'tracks': [{'elapsed': ticks}]}
"""
        tests = suite("""
def test_time(self):
    values = [120, 2]
    expected = {'tracks': [{'elapsed': 122}]}
    result = core.build(values)
    self.assertEqual(result, expected, 'private assertion note')

def test_empty(self):
    self.assertEqual(core.build([]), {'tracks': [{'elapsed': 0}]})

def test_command(self):
    self.assertEqual(cli.main([]), 2)
""")
        report = test_oracle.audit(tests, trusted)
        self.assertEqual(report['status'], 'CONFLICT')
        self.assertTrue(report['repeatable'])
        self.assertEqual(report['passed'], ['test_delivery.Checks.test_empty'])
        self.assertEqual(report['excluded'], ['test_delivery.Checks.test_command'])
        self.assertEqual(report['conflicts'], [
            {'method': 'test_delivery.Checks.test_time', 'detail': 'assertion operands 122000 and 122'}])
        self.assertNotIn('private assertion note', json.dumps(report))

    def test_subtests_raises_and_import_aliases(self):
        tests = suite("""
def test_cases(self):
    from core import build as measure
    for n in [1, 5, 7]:
        with self.subTest(n=n):
            self.assertEqual(n * 3, measure(n))

def test_invalid(self):
    with self.assertRaises(ValueError):
        core.build(-1)

def test_direct(self):
    assert core.build(2) == 6
""")
        report = test_oracle.audit(tests, REFERENCE)
        self.assertEqual(report['status'], 'PASS', report)
        self.assertEqual(len(report['passed']), 3)
        wrong = test_oracle.audit(tests.replace('n * 3', 'n * 4'), REFERENCE)
        self.assertEqual(wrong['status'], 'CONFLICT')
        self.assertEqual(wrong['conflicts'][0]['method'], 'test_delivery.Checks.test_cases')

    def test_no_credit_for_unobserved_or_ambiguous_cases(self):
        for body in ['self.assertEqual(3, 3)', 'self.assertEqual(cli.main([]), 2)',
                     'core.build(1)\nself.assertTrue(True)', 'core.build(1) + 3',
                     'self.skipTest("skipped")', 'self.assertTrue(core.build(2))\ncli.main([])',
                     'self.assertEqual(core.build(-1), 2)', 'raise AssertionError("not an API check")']:
            with self.subTest(body=body):
                code = suite('def test_unclear(self):\n' + indent(body, '    '))
                self.assertEqual(test_oracle.audit(code, REFERENCE)['status'], 'UNVERIFIED')

    def test_broken_reference_and_duplicate_inventory(self):
        self.assertEqual(test_oracle.audit(GOOD, 'def broken(')['status'], 'UNVERIFIED')
        self.assertEqual(test_oracle.audit(GOOD, '')['status'], 'INVALID')
        self.assertEqual(test_oracle.audit(None, REFERENCE)['status'], 'INVALID')
        row = ['test_delivery.Test.test_one', 'ok', None]
        with patch.object(test_oracle.trial_sandbox, 'run', return_value=(0, json.dumps([row, row]), '')):
            self.assertEqual(test_oracle.audit(GOOD, REFERENCE)['status'], 'UNVERIFIED')

    def test_isolation_errors_and_nonrepeatability_do_not_pass(self):
        with patch.object(test_oracle.trial_sandbox, 'run', return_value=(125, '', 'unavailable')):
            result = test_oracle.audit(GOOD, REFERENCE)
            self.assertEqual(result['status'], 'UNVERIFIED')
            self.assertFalse(result['repeatable'])
        with patch.object(test_oracle, '_observe', side_effect=[{'a': ('ok', None)}, {}]):
            result = test_oracle.audit(GOOD, REFERENCE)
            self.assertEqual(result['status'], 'UNVERIFIED')
            self.assertFalse(result['repeatable'])

    def test_assert_in_an_unvisited_branch_does_not_count(self):
        tests = suite("""
def test_never(self):
    n = core.build(0) + 0
    if n:
        assert n > 0
""")
        self.assertEqual(test_oracle.audit(tests, REFERENCE)['status'], 'UNVERIFIED')
