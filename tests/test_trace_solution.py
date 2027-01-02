"""Offline single-module replays use the same checks as project traces."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from textwrap import indent
import unittest
from unittest.mock import patch

from aura import fault_trace as ft


SOURCE = """def twice(n):
    if n < 0:
        raise ValueError('private diagnostic')
    return 2*n
"""


def suite(body):
    return 'import unittest, solution\nclass Cases(unittest.TestCase):\n' + indent(body, '    ')


GOOD = suite('def test_ok(self): self.assertEqual(solution.twice(1), 2)')
ID = 'test_hidden.Cases.test_ok'


class TraceSolutionTests(unittest.TestCase):
    def rejected(self, source, tests):
        with self.assertRaises(ValueError) as caught:
            ft.trace_solution(source, tests)
        self.assertEqual(str(caught.exception), 'incomplete or inconsistent isolated trace')
        self.assertIsNone(caught.exception.__context__)

    def test_direct_import_assertions_errors_and_subtests(self):
        tests = """import unittest
from solution import twice

class Cases(unittest.TestCase):
    def test_ok(self):
        assert twice(2) == 4

    def test_raises(self):
        with self.assertRaises(ValueError):
            twice(-1)

    def test_wrong(self):
        self.assertEqual(twice(2), 1, 'private diagnostic')

    def test_error(self):
        twice(-1)

    def test_partial(self):
        for n in (1, 2):
            with self.subTest(n=n):
                self.assertEqual(twice(n), 4)

class More(unittest.TestCase):
    def test_ok(self):
        self.assertEqual(twice(3), 6)
"""
        output = io.StringIO()
        with redirect_stdout(output), redirect_stderr(output):
            results = ft.trace_solution("print('private diagnostic')\n" + SOURCE, tests)
        self.assertEqual(output.getvalue(), '')
        self.assertEqual(results, {
            ID: True,
            'test_hidden.Cases.test_raises': True,
            'test_hidden.Cases.test_wrong': False,
            'test_hidden.Cases.test_error': False,
            'test_hidden.Cases.test_partial': False,
            'test_hidden.More.test_ok': True,
        })
        self.assertEqual(list(results), sorted(results))

    def test_two_fresh_offline_directories_and_boolean_only_output(self):
        folders = []
        run = ft.trial_sandbox.run

        def record(root, argv):
            folders.append(root)
            self.assertEqual({p.name: p.read_text() for p in root.iterdir()},
                             {'solution.py': SOURCE, 'test_hidden.py': GOOD})
            status, out, err = run(root, argv)
            self.assertEqual(json.loads(out), {ID: True})
            return status, out, err

        with patch.object(ft.trial_sandbox, 'run', side_effect=record):
            self.assertEqual(ft.trace_solution(SOURCE, GOOD), {ID: True})
        self.assertEqual(len(folders), 2)
        self.assertNotEqual(*folders)
        self.assertFalse(any(p.exists() for p in folders))

    def test_no_execution_of_invalid_inputs(self):
        with patch.object(ft.trial_sandbox, 'run') as run:
            for source in [None, '', b'pass', 'pass\x00', 'é' * ft.MAX_BYTES]:
                self.rejected(source, GOOD)
            for tests in [None, '', 'def broken(', 'import unittest', GOOD + GOOD,
                          GOOD + '\ndef test_free(): pass']:
                self.rejected(SOURCE, tests)
            run.assert_not_called()

    def test_module_import_failures_do_not_fabricate_test_outcomes(self):
        lazy = GOOD.replace('import unittest, solution', 'import unittest').replace(
            'self.assertEqual', 'import solution; self.assertEqual')
        for source in ['def broken(', "raise ImportError('private diagnostic')"]:
            self.rejected(source, lazy)
        self.rejected(SOURCE, 'from solution import missing\n' + GOOD)

    def test_skips_unobserved_checks_and_incomplete_discovery_rejected(self):
        for tests in [
            suite('def test_ok(self): solution.twice(1)'),
            suite('def test_ok(self): self.assertTrue(True)'),
            suite('def test_ok(self):\n    if solution.twice(0): assert False'),
            suite('def test_ok(self): self.skipTest("private diagnostic")'),
            suite('@unittest.expectedFailure\ndef test_ok(self): self.fail()'),
            GOOD + '\ndef load_tests(*args): return unittest.TestSuite()',
        ]:
            with self.subTest(tests=tests):
                self.rejected(SOURCE, tests)

    def test_unstable_missing_malformed_and_failed_replays_rejected(self):
        good = (0, json.dumps({ID: True}), '')
        for reply in [
            (125, '', 'private diagnostic'), (0, good[1], 'private diagnostic'),
            (0, '{}', ''), (0, 'private diagnostic', ''), (0, '{"other":true}', ''),
            (0, json.dumps({ID: 1}), ''), (0, json.dumps({ID: False}), ''),
            (0, '{"%s":false,"%s":true}' % (ID, ID), ''),
        ]:
            with self.subTest(reply=reply), patch.object(
                    ft.trial_sandbox, 'run', side_effect=[good, reply]):
                self.rejected(SOURCE, GOOD)
