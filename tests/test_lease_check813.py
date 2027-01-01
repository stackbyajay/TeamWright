"""Offline controls only. Do not use these sources in model prompts."""
import subprocess
from unittest import TestCase
from unittest.mock import patch

from aura import verify813
from tests.test_verify813 import SET_CONTROL, pin
from tools import lease_check813 as lease


class SupplementalLeaseChecks(TestCase):
    def test_supplied_control_passes(self):
        result = lease.verify(SET_CONTROL, pin(SET_CONTROL))
        self.assertEqual(result, dict(id='state-01', scope='SUPPLEMENTAL_ONLY',
                        source=pin(SET_CONTROL), status='PASS', passed=8, total=8, failed_cases=[]))

    def test_byte_narrowing_evades_frozen_cases_but_fails_supplement(self):
        source = SET_CONTROL.replace('add(change)', 'add(change & 255)').replace(
            'discard(-change)', 'discard((-change) & 255)')
        base = verify813.verify('state-01', source, pin(source))
        self.assertEqual((base['status'], base['candidate_passes'], base['total']), ('PASS', 787, 787))
        result = lease.verify(source, pin(source))
        self.assertEqual(result['status'], 'FAIL')
        self.assertIn('byte-collision', result['failed_cases'])
        self.assertIn('unknown-revocation', result['failed_cases'])
        self.assertEqual(result['passed'] + len(result['failed_cases']), result['total'])

    def test_missing_or_changed_inspection_never_starts(self):
        with patch.object(lease.subprocess, 'run') as run:
            for digest in (None, '', pin(SET_CONTROL + ' ')):
                with self.assertRaisesRegex(ValueError, 'inspect exact'):
                    lease.verify(SET_CONTROL, digest)
            run.assert_not_called()

    def test_unsupported_syntax_is_a_policy_error(self):
        source = SET_CONTROL.replace('for change in events:', 'for change in iter(events):')
        with self.assertRaisesRegex(ValueError, 'policy'):
            lease.verify(source, pin(source))

    def test_isolation_failure_or_invalid_output_never_passes(self):
        for status, raw in ((66, b''), (0, b''), (0, b'0'*64 + bytes([1]*8)),
                            (0, pin(SET_CONTROL).encode('ascii') + bytes([2]*8))):
            with patch.object(lease.subprocess, 'run',
                              return_value=subprocess.CompletedProcess([], status, raw)):
                with self.assertRaises(ValueError):
                    lease.verify(SET_CONTROL, pin(SET_CONTROL))
