"""Controls for offline scoring. No provider requests or model-generated code."""
from copy import deepcopy
import json
from pathlib import Path
import signal
import subprocess
import unittest
from unittest.mock import patch

from aura import comparison_grade as verifier
from aura.comparison_cases import CASES, REFERENCE


RING = CASES['ring']
SLOTS = {'ring_slots': REFERENCE['ring']['ring_slots']}


class Protocol(unittest.TestCase):
    def test_empty_sources_have_no_credit(self):
        report = verifier.grade(RING, {})
        self.assertEqual((report['status'], report['passed'], report['total']),
                         ('BLOCKED', 0, 15))
        self.assertEqual(report['parts']['ring_counts']['reason'], 'MISSING_SOURCE')
        self.assertEqual(report['parts']['ring_report']['reason'], 'PREREQUISITE')

    @patch('aura.comparison_grade.subprocess.run')
    def test_invalid_inventory_and_format_do_not_start_child(self, run):
        case = deepcopy(RING)
        case['checks']['ring_counts'].pop()
        with self.assertRaises(ValueError):
            verifier.grade(case, SLOTS)
        case = deepcopy(RING)
        case['parts'][2]['needs'].pop()
        with self.assertRaises(ValueError):
            verifier.grade(case, SLOTS)
        with self.assertRaises(ValueError):
            verifier.grade(RING, {'unknown': 'def unknown(): pass'})
        for text in [None, [], '', '   ', '~~~def f(): pass', 'a'*16385, '\ud800']:
            report = verifier.grade(RING, {'ring_counts': text})
            self.assertEqual((report['status'], report['passed'], report['total']),
                             ('FAIL', 0, 15))
        run.assert_not_called()

    @patch('aura.comparison_grade.subprocess.run')
    def test_verifier_failures_stop_credit(self, run):
        for code in (0, 1, -9, 41, 47, 49, 66, 75, 255):
            run.return_value = subprocess.CompletedProcess([], code)
            report = verifier.grade(RING, SLOTS)
            self.assertEqual((report['status'], report['passed']), ('ERROR', 0))
        args, kwargs = run.call_args
        self.assertEqual(args[0][1:4], ['-I', '-S', '-B'])
        self.assertEqual(kwargs['env'], {})
        self.assertLessEqual(kwargs['timeout'], 5)
        self.assertFalse(Path(kwargs['cwd']).exists())
        entries, checks = json.loads(kwargs['input'])
        self.assertEqual(entries, [['ring_slots', 3, SLOTS['ring_slots']]])
        self.assertEqual(checks, RING['checks']['ring_slots'])
        run.return_value = subprocess.CompletedProcess([], -signal.SIGXCPU)
        row = verifier.grade(RING, SLOTS)['parts']['ring_slots']
        self.assertEqual((row['status'], row['reason']), ('FAIL', 'RESOURCE_LIMIT'))
        for issue in (OSError(), subprocess.TimeoutExpired([], 5)):
            run.side_effect = issue
            self.assertEqual(verifier.grade(RING, SLOTS)['status'], 'ERROR')


class RestrictedChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        probe = verifier.grade(RING, SLOTS)['parts']['ring_slots']
        if probe['reason'] == 'ISOLATION_UNAVAILABLE':
            raise unittest.SkipTest('requires Linux with libseccomp and resource limits')
        if probe['status'] != 'PASS':
            raise AssertionError(probe)

    def test_all_reference_and_independent_failure_controls(self):
        for key, case in CASES.items():
            with self.subTest(key=key):
                sources = REFERENCE[key]
                report = verifier.grade(case, sources)
                self.assertEqual((report['status'], report['passed'], report['total']),
                                 ('PASS', 15, 15))
                a, b, c = [p['name'] for p in case['parts']]
                wrong = sources[a].split(':', 1)[0] + ': return "wrong"'
                report = verifier.grade(case, {**sources, a: wrong})
                self.assertEqual((report['status'], report['passed'], report['total']),
                                 ('FAIL', 5, 15))
                self.assertEqual(report['parts'][b]['status'], 'PASS')
                self.assertEqual(report['parts'][c]['status'], 'BLOCKED')

    def test_partial_results_and_no_oracle_mutation(self):
        partial = 'def ring_slots(start, count, size): return []'
        report = verifier.grade(RING, {'ring_slots': partial})
        self.assertEqual((report['passed'], report['total']), (1, 15))
        self.assertEqual(report['parts']['ring_slots']['reason'], 'WRONG_ANSWER')
        source = 'def first_trip(states): states.append(1)'
        frozen = deepcopy(CASES['alarm'])
        out = verifier.grade(CASES['alarm'], {'first_trip': source})
        self.assertEqual(out['parts']['first_trip']['passed'], 0)
        self.assertEqual(CASES['alarm'], frozen)

    def test_nested_bool_float_tuple_never_equal_int_list(self):
        for expr in ('[[True]]', '[[1.0]]', '[(1,)]'):
            case = deepcopy(RING)
            for row in case['checks']['ring_slots']:
                row[1] = [[1]]
            source = 'def ring_slots(start, count, size): return ' + expr
            report = verifier.grade(case, {'ring_slots': source})
            self.assertEqual((report['passed'], report['status']), (0, 'FAIL'))

    def test_unsupported_syntax_signature_runtime_and_wrong_output(self):
        signature = 'def ring_slots(start, count, size): '
        for source, reason in (
            (signature + 'import math', 'UNSUPPORTED_SYNTAX'),
            (signature + '(', 'INVALID_PYTHON'),
            (signature + 'return 1/0', 'RUNTIME_EXCEPTION'),
            (signature + 'return None', 'WRONG_ANSWER'),
            ('def other(start, count, size): return []', 'SIGNATURE_MISMATCH'),
            ('def ring_slots(): return []', 'SIGNATURE_MISMATCH'),
            (signature + 'return []\npass', 'SIGNATURE_MISMATCH'),
        ):
            with self.subTest(reason=reason):
                report = verifier.grade(RING, {'ring_slots': source})
                row = report['parts']['ring_slots']
                self.assertEqual((row['status'], row['reason']), ('FAIL', reason))

    def test_lambda_sort_is_supported(self):
        source = ('def priority_order(priorities):\n'
                  '    return sorted(range(len(priorities)), key=lambda i: -priorities[i])')
        report = verifier.grade(CASES['dispatch'], {'priority_order': source})
        self.assertEqual(report['parts']['priority_order']['passed'], 5)

    def test_positional_names_and_simple_annotations(self):
        source = ('def ring_counts(x: int, y: int, z: int):\n'
                  '    return [min(x-y,z), max(x-y-z,0)]')
        report = verifier.grade(RING, dict(REFERENCE['ring'], ring_counts=source))
        self.assertEqual(report['status'], 'PASS')

    def test_next_and_named_exception_handlers_only(self):
        for body, status in (
            ('return next((i for i, v in enumerate(s) if v), -1)', 'PASS'),
            ('try: return s.index(1)\n    except ValueError: return -1', 'PASS'),
            ('try: return [i for i,v in enumerate(s) if v][0]\n'
             '    except IndexError: return -1', 'PASS'),
            ('try: return s.index(1)\n    except: return -1', 'FAIL'),
            ('try: return s.index(1)\n    except Exception: return -1', 'FAIL'),
        ):
            source = 'def first_trip(s):\n    ' + body
            row = verifier.grade(CASES['alarm'], {'first_trip': source})['parts']['first_trip']
            self.assertEqual(row['status'], status)
            if status == 'FAIL':
                self.assertEqual(row['reason'], 'UNSUPPORTED_SYNTAX')

    def test_output_only_reimplementation_is_not_an_integration(self):
        # Both helper calls on an empty input cannot stand for a real handoff.
        for calls in ('', '    ring_slots(read, 0, size) if written == read else None\n'):
            source = ('def ring_report(written, read, size):\n'
                      '    kept,lost = ring_counts(written,read,size)\n' + calls +
                      '    return [[i % size for i in range(written-kept, written)],lost]')
            report = verifier.grade(RING, dict(REFERENCE['ring'], ring_report=source))
            self.assertEqual((report['status'], report['passed']), ('FAIL', 10))
            self.assertEqual(report['parts']['ring_report']['reason'], 'MISSING_HANDOFF')

    def test_invalid_thresholds_and_empty_inputs_may_short_circuit(self):
        source = REFERENCE['alarm']['alarm_report'].replace(
            '    states = ', '    if not samples: return [[], -1]\n    states = ')
        report = verifier.grade(CASES['alarm'], dict(REFERENCE['alarm'], alarm_report=source))
        self.assertEqual(report['status'], 'PASS')
