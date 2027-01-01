"""Offline controls. No provider calls or edits to model outputs."""
import os
import subprocess
import unittest
from unittest.mock import patch

from aura import ramp_check, ramp_oracle, ramp_trace

SOURCE = ramp_trace.public_task()['starter']


class BoundedCheck(unittest.TestCase):
    def test_pinned_original_in_fresh_child(self):
        with patch.object(ramp_check.subprocess, 'run', wraps=subprocess.run) as run:
            result = ramp_check.verify(SOURCE)
            args, options = run.call_args
            self.assertIn('-IBS', args[0])
            self.assertEqual(options['env'], {'PATH': os.defpath})
            self.assertEqual(options['timeout'], 30)
            self.assertFalse(os.path.exists(options['cwd']))
        self.assertEqual(result['status'], 'FAIL')
        self.assertEqual(result['probe_checks'], {'public': False, 'A': True, 'B': False})
        self.assertEqual(result['tests'], 62496)
        self.assertEqual(result['remaining'], 4058)
        self.assertEqual(result['regressions'], 0)

    def test_private_probes_required_even_after_full_domain_pass(self):
        # An existing reviewed reference is only a positive control for the grader.
        expected = ramp_oracle.oracle
        result = ramp_oracle.compare(expected, ramp_trace.starter())
        checks = ramp_check._probes(expected)
        self.assertEqual(checks, {'public': True, 'A': True, 'B': True})
        result['probe_checks'] = checks
        self.assertEqual(ramp_check._validate_result(result)['status'], 'PASS')
        for label in checks:
            with self.subTest(label=label), self.assertRaises(ValueError):
                ramp_check._validate_result(dict(result, probe_checks={**checks, label: False}))
        with self.assertRaises(ValueError):
            ramp_check._validate_result(dict(result, probe_checks={'public': True}))

    def test_malformed_or_unsupported(self):
        invalid = [
            'import os\n' + SOURCE, '@classmethod\n' + SOURCE,
            SOURCE.replace('start, targets', 'start: int, targets'),
            SOURCE.replace('num, den):', 'num, den=3):'),
            SOURCE.replace('level = start', 'level = ramp(start, targets, num, den)'),
            SOURCE.replace('level = start', 'print(1)'),
            SOURCE.replace('level = start', 'while True: pass'),
            SOURCE.replace('level = start', 'targets[0] = 4'),
            SOURCE.replace('level = start', 'alias = targets'),
            SOURCE.replace('output.append', 'targets.append'),
            SOURCE.replace('output.append', 'output.extend'),
            SOURCE.replace('for target in targets:', 'for target in output:'),
            SOURCE.replace('level = start', 'for z in targets: pass'),
            SOURCE.replace('level = start', 'level = 3 ** 2'),
            SOURCE.replace('level = start', 'level = ' + ' + '.join(['1']*90)),
        ]
        for source in invalid:
            with self.subTest(source=source[:120]), self.assertRaises(ValueError):
                ramp_check._parse(source)

    def test_rejection_from_child_reaches_caller(self):
        with self.assertRaises(ValueError):
            ramp_check.verify('import os\n' + SOURCE)
        for source in ('', ' '*8193, '₹'*3000, b'not source'):
            with self.assertRaises(ValueError):
                ramp_check.verify(source)

    def test_timeout_and_invalid_exit_do_not_produce_credit(self):
        with patch.object(ramp_check.subprocess, 'run', side_effect=subprocess.TimeoutExpired([], 30)):
            with self.assertRaisesRegex(ValueError, 'wall limit'):
                ramp_check.verify(SOURCE)
        with patch.object(ramp_check.subprocess, 'run', return_value=subprocess.CompletedProcess([], -9)):
            with self.assertRaises(ValueError):
                ramp_check.verify(SOURCE)
