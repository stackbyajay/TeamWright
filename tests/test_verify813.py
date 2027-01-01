"""Local controls with inspected synthetic inputs. Never include tests in prompts."""
import ast
from hashlib import sha256
import json
import os
import subprocess
import sys
from unittest import TestCase
from unittest.mock import patch

from aura import oracles813, verify813


def pin(source):
    return sha256(source.encode('utf-8')).hexdigest()


KEY = 'boundaries-02'
STARTER = verify813._STARTERS[KEY]
# Hand-checked offline controls only. No proposed model output is used here.
POSITIVE = '''def solve(values, key):
    return sum(1 for v in values if v == key)
'''
SET_CONTROL = '''def solve(events):
    active = set()
    out = []
    for change in events:
        if change == 0:
            pass
        elif change > 0:
            active.add(change)
        else:
            active.discard(-change)
        out.append(len(active))
    return out
'''


class OfflineSolver(TestCase):
    def test_measured_success_in_isolated_child(self):
        with patch.dict(os.environ, {'TW_SENTINEL':'not-for-child'}), \
                patch.object(verify813.subprocess, 'run', wraps=subprocess.run) as run:
            got = verify813.verify(KEY, POSITIVE, pin(POSITIVE))
        self.assertEqual(got, oracles813.compare(KEY, oracles813._EXPECT[KEY]))
        self.assertEqual(got['status'], 'PASS')
        run.assert_called_once()
        args, options = run.call_args
        self.assertIn('-IBS', args[0])
        self.assertNotIn(POSITIVE, args[0])
        self.assertEqual(options['input'], POSITIVE.encode())
        self.assertEqual(options['env'], {'PATH': os.defpath})
        self.assertTrue(options['close_fds'])
        self.assertFalse(os.path.exists(options['cwd']))
        self.assertEqual(options['timeout'], 30)

    def test_data_structures_and_exact_counts(self):
        row = verify813.verify('state-01', SET_CONTROL, pin(SET_CONTROL))
        self.assertEqual(row['status'], 'PASS')
        self.assertEqual(row['controls_passed'], row['independent_controls'])
        self.assertEqual(row['candidate_passes'], row['total'])
        self.assertEqual(row['fixed'], row['original_failures'])
        self.assertEqual(row['regressions'], 0)
        self.assertEqual(row, oracles813.compare('state-01', oracles813._EXPECT['state-01']))

    def test_original_measured_as_failure(self):
        actual = verify813.verify(KEY, STARTER, pin(STARTER))
        self.assertEqual(actual, oracles813.compare(KEY, oracles813._starter(KEY)))
        self.assertEqual(actual['status'], 'FAIL')
        self.assertEqual(actual['fixed'], 0)
        self.assertGreater(actual['candidate_failures'], 0)

    def test_mutating_candidate_has_no_credit(self):
        source = 'def solve(values, key):\n    values.append(key)\n    return 0\n'
        row = verify813.verify(KEY, source, pin(source))
        self.assertEqual(row['candidate_passes'], 0)
        self.assertEqual(row['status'], 'FAIL')

    def test_all_starters_and_common_forms_are_accepted_by_parser(self):
        for key,source in verify813._STARTERS.items():
            self.assertIsInstance(verify813._parse(key,source), ast.Module)
        snippets = [
            'return sum(1 for x in sorted(values, reverse=True) if x < key)',
            'counts = {k: values.count(k) for k in set(values)}\n    return counts.get(key, 0)',
            'return len([i for i, x in enumerate(values) if x == key])',
            'bits = [(n >> 1) & 7 for n in values]\n    return sum(bits)',
            'return int(f"{key:08b}"[::-1], 2)',
            'return sum(pair[0] for pair in zip(values, values[1:]))',
        ]
        for s in snippets:
            with self.subTest(body=s):
                tree = verify813._parse(KEY, 'def solve(values, key):\n    '+s+'\n')
                self.assertIsInstance(tree, ast.Module)

    def test_bad_identity_or_digest_blocks_before_launch(self):
        cases = [
            ('unknown', POSITIVE, pin(POSITIVE)), (KEY, POSITIVE, pin(STARTER)),
            (KEY, POSITIVE + ' ', pin(POSITIVE)), (KEY, POSITIVE, None),
            (KEY, POSITIVE.encode(), pin(POSITIVE)), (KEY, '', pin('')),
            (KEY, 'x' * 8193, ''), (KEY, '₹' * 3000, pin('₹'*3000)),
        ]
        with patch.object(verify813.subprocess, 'run') as run:
            for args in cases:
                with self.assertRaises(ValueError):
                    verify813.verify(*args)
            run.assert_not_called()

    def test_unsupported_language_is_never_executed(self):
        # Parse negative fixtures only.
        for bad in ('import os\n'+POSITIVE, '@staticmethod\n'+POSITIVE,
                    POSITIVE + 'x = 5', 'def solve(): pass', POSITIVE+POSITIVE,
                    POSITIVE.replace('values, key', 'values, key=0'),
                    POSITIVE.replace('values, key', 'values, key: int'),
                    POSITIVE.replace('key):', 'key) -> int:'),
                    'async '+POSITIVE, 'invalid Python.', POSITIVE.replace('sum', 'solve'),
                    'def solve(values, key):\n    return '+' + '.join('1' for _ in range(200))):
            with self.subTest(source=bad[:50]), self.assertRaises(ValueError):
                verify813._parse(KEY,bad)
        for expr in ('print(values)', 'open("log")', 'values.__class__', '__builtins__',
                     'values.copy', 'str.format(key)', 'exec("pass")', 'values[0]()',
                     'getattr(values, "copy")', 'sorted(values, key=lambda x: x)'):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                verify813._parse(KEY,'def solve(values, key):\n    return '+expr)

    def test_parser_rejection_reaches_parent_for_wrong_signature(self):
        with self.assertRaisesRegex(ValueError, 'syntax, signature'):
            verify813.verify('audio-01', POSITIVE, pin(POSITIVE))

    def test_explicit_protection_against_unavailable_isolation(self):
        with patch.object(sys, 'platform', 'other'), patch.object(verify813.subprocess, 'run') as run:
            with self.assertRaisesRegex(ValueError, 'Linux'):
                verify813.verify(KEY,POSITIVE,pin(POSITIVE))
            run.assert_not_called()
        with patch.object(verify813.subprocess,'run',
                          return_value=subprocess.CompletedProcess([],66,b'')):
            with self.assertRaisesRegex(ValueError,'isolation unavailable'):
                verify813.verify(KEY,POSITIVE,pin(POSITIVE))

    def test_timeout_crash_or_unavailable_process_never_passes(self):
        for error in (subprocess.TimeoutExpired([],30),OSError('unavailable')):
            with patch.object(verify813.subprocess,'run',side_effect=error) as run:
                with self.assertRaises(ValueError):
                    verify813.verify(KEY,POSITIVE,pin(POSITIVE))
                run.assert_called_once()
        with patch.object(verify813.subprocess,'run',
                          return_value=subprocess.CompletedProcess([],-9,b'{}')):
            with self.assertRaises(ValueError):
                verify813.verify(KEY,POSITIVE,pin(POSITIVE))

    def test_malformed_or_misbound_measurements_are_rejected(self):
        expected = oracles813.compare(KEY,oracles813._EXPECT[KEY])
        signature = pin(POSITIVE)
        def encode(row):
            return json.dumps(dict(source=signature,result=row)).encode()
        altered = [dict(expected, id='audio-01'), dict(expected, total=1),
                   dict(expected, extra=1), dict(expected, candidate_failures=False),
                   dict(expected, controls_passed=0), dict(expected, regressions=-1),
                   dict(expected, fixed=0), dict(expected, candidate_passes=0),
                   dict(expected, status='FAIL')]
        for raw in [b'', b'x'*4097, b'[]', b'{"result":{},"result":{}}',
                    b'{', b'{"source":"wrong","result":{}}', *map(encode,altered)]:
            with self.subTest(data=raw[:100]), self.assertRaises(ValueError):
                verify813._checked(KEY,signature,raw)
