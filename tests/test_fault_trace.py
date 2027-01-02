"""Independent, synthetic per-test coverage fixtures."""
import json
from textwrap import indent
import unittest
from unittest.mock import patch

from aura import fault_trace as ft


FILES = {
    'core.py': 'def double(n):\n    if n < 0:\n        raise ValueError("secret")\n    return 2*n\n',
    'pipeline.py': 'from core import double\ndef run(n):\n    return double(n)\n',
    'cli.py': 'import pipeline\n',
    'README.md': 'A measurement fixture.',
}


def suite(body):
    return 'import unittest, core, pipeline\nclass Checks(unittest.TestCase):\n' + indent(body, '    ')


GOOD = suite('def test_one(self): self.assertEqual(pipeline.run(2), 4)')
ID = 'test_public.Checks.test_one'


def row(passed, core, pipeline):
    return dict(passed=passed, lines={'core.py': core, 'pipeline.py': pipeline})


class FaultTraceTests(unittest.TestCase):
    def test_hidden_ids_distinct_lines_failures_and_errors(self):
        source = suite("""
def check(self, n):
    assert pipeline.run(n) == 2*n

def test_repeated(self):
    for i in range(5):
        self.check(i)

def test_expected(self):
    with self.assertRaises(ValueError):
        core.double(-1)

def test_wrong(self):
    self.assertEqual(pipeline.run(2), 3, 'secret')

def test_error(self):
    pipeline.run(-1)

def test_partial(self):
    for i in [1, 2]:
        with self.subTest(i=i):
            self.assertEqual(core.double(i), 4)
""")
        self.assertEqual(ft.trace(FILES, source, private=True), {
            'test_hidden.Checks.test_repeated': row(True, [2, 4], [3]),
            'test_hidden.Checks.test_expected': row(True, [2, 3], []),
            'test_hidden.Checks.test_wrong': row(False, [2, 4], [3]),
            'test_hidden.Checks.test_error': row(False, [2, 3], [3]),
            'test_hidden.Checks.test_partial': row(False, [2, 4], []),
        })

    def test_fresh_offline_copies(self):
        folders = []
        run = ft.trial_sandbox.run

        def record(root, argv):
            self.assertEqual({p.name for p in root.iterdir()}, set(FILES) | {'test_public.py'})
            self.assertEqual((root / 'test_public.py').read_text(), GOOD)
            folders.append(root)
            return run(root, argv)

        with patch.object(ft.trial_sandbox, 'run', side_effect=record):
            self.assertEqual(ft.trace(FILES, GOOD), {ID: row(True, [2, 4], [3])})
        self.assertEqual(len(set(folders)), 2)
        self.assertFalse(any(p.exists() for p in folders))

    def test_invalid_inputs_are_rejected_before_launch(self):
        with patch.object(ft.trial_sandbox, 'run') as run:
            for files, source, private in [
                (FILES | {'../other.py': 'x'}, GOOD, False),
                ({'core.py': 'pass'}, GOOD, False),
                (FILES | {'README.md': 'é' * ft.MAX_BYTES}, GOOD, False),
                (FILES | {'core.py': b'pass'}, GOOD, False),
                (FILES, GOOD, 1), (FILES, '', False), (FILES, None, False),
                (FILES, 'class Broken(', False), (FILES, 'import unittest', False),
                (FILES, GOOD + GOOD, False),
                (FILES, GOOD + '\n    def test_one(self): pass', False),
                (FILES, GOOD + '\ndef test_free(): pass', False),
                (FILES, suite('async def test_one(self): pass'), False),
            ]:
                with self.assertRaises(ValueError):
                    ft.trace(files, source, private=private)
            run.assert_not_called()

    def test_incomplete_and_silent_tests_never_pass(self):
        for source in [
            suite('def test_x(self): pass'),
            suite('def test_x(self): core.double(2)'),
            suite('def test_x(self): core.double(2); self.assertRaises(ValueError)'),
            suite('def setUp(self): self.assertTrue(core.double(2))\ndef test_x(self): pass'),
            suite('def test_x(self): self.assertTrue(True)'),
            suite('def test_x(self):\n    if core.double(0): assert False'),
            suite('def test_x(self): yield core.double(1)'),
            suite('def test_x(self): self.skipTest("secret")'),
            suite('@unittest.expectedFailure\ndef test_x(self): self.fail("secret")'),
            suite('@unittest.expectedFailure\ndef test_x(self): self.assertTrue(core.double(2))'),
            GOOD + '\ndef load_tests(*args): return unittest.TestSuite()',
            GOOD + '\nAlias = Checks',
        ]:
            with self.subTest(source=source):
                with self.assertRaises(ValueError) as error:
                    ft.trace(FILES, source)
                self.assertNotIn('secret', str(error.exception))

    def test_isolation_errors_bad_results_and_unstable_replays(self):
        good = row(True, [2, 4], [3])

        def output(item):
            return 0, json.dumps({ID: item}), ''

        for reply in [
            (125, '', 'secret'), (0, '{}', ''), (0, 'secret', ''),
            (0, '{"x":1,"x":2}', ''), (0, json.dumps({'wrong': good}), ''),
            output(good | {'extra': 'secret'}), output(row(1, [2], [3])),
            output(row(True, [], [])), output(row(True, [True], [])),
            output(row(True, [5], [])), output(row(True, [4, 2], [])),
            output(row(True, [2, 2], [])), output(row(True, [2], [0])),
            output(row(False, [2, 4], [3])), output(row(True, [2], [3])),
        ]:
            with self.subTest(reply=reply), patch.object(
                    ft.trial_sandbox, 'run', side_effect=[output(good), reply]):
                with self.assertRaises(ValueError) as error:
                    ft.trace(FILES, GOOD)
                self.assertNotIn('secret', str(error.exception))
                self.assertIsNone(error.exception.__context__)
