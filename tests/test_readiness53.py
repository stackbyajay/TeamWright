"""Synthetic evidence only. The numbers here are deliberately invented."""
from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timezone
from decimal import localcontext
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import readiness

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)


def evidence():
    return dict(
        service='gemini-developer-api', model='gemini-9.9-fixture-001', model_status='exact',
        tier='paid', observed_at='2026-12-28T17:25:00+05:30', source='configuration',
        quota=dict(source='project', other_caps='clear',
                   limits=dict(rpm=4, input_tpm=4096, rpd=5),
                   remaining=dict(rpm=3, input_tpm=3072, rpd=3)),
        pricing=dict(source='official', as_of='2026-12-28', reasoning='within-output-cap',
                     input_per_million_usd='1.25', output_per_million_usd='3.75'))


class Readiness(TestCase):
    def check(self, data, status='HOLD'):
        with patch('socket.socket', side_effect=AssertionError('unexpected networking')):
            result = readiness.assess(data, now=NOW)
        self.assertEqual(result['status'], status, result)
        self.assertEqual(bool(result['issues']), status == 'HOLD')
        self.assertIs(result['authority_granted'], False)
        self.assertIsNone(result['hard_spend_cap_usd'])
        self.assertEqual(result['provider_calls'], 0)
        return result

    def test_exact_plan_never_authorises_work(self):
        with localcontext() as ctx:
            ctx.prec = 2
            result = self.check(evidence(), 'ELIGIBLE_FOR_OWNER_REVIEW')
        self.assertEqual(result['estimated_usd'], '0.00672')
        self.assertEqual(result['required'], dict(rpm=3, input_tpm=3072, rpd=3))
        self.assertEqual([result[k] for k in ('calls_planned', 'input_per_call', 'output_per_call')],
                         [3, 1024, 256])

    def test_report_shows_checked_balances_and_rates_only(self):
        data = evidence()
        data['quota']['remaining']['rpm'] = 1
        result = self.check(data)
        self.assertEqual(result['project_quota']['limits'], data['quota']['limits'])
        self.assertEqual(result['project_quota']['remaining'], data['quota']['remaining'])
        self.assertEqual(result['observed_at'], data['observed_at'])
        self.assertEqual(result['pricing'], data['pricing'])
        data['quota']['remaining'].update(rpm=99, input_tpm='sample')
        data['pricing']['source'] = 'sample'
        result = self.check(data)
        self.assertIsNone(result['project_quota']['remaining']['rpm'])
        self.assertIsNone(result['project_quota']['remaining']['input_tpm'])
        self.assertIsNone(result['pricing'])
        self.assertNotIn('sample', json.dumps(result))
        for case in (dict(observed_at='2026-12-27T12:00:00Z'),
                     dict(quota=dict(data['quota'], source='published'))):
            self.assertIsNone(self.check(dict(data, **case))['project_quota'])

    def test_zero_cost_requires_explicit_free_tier_and_rates(self):
        data = evidence()
        data['tier'] = 'free'
        self.assertIsNone(self.check(data)['estimated_usd'])
        data['pricing'].update(source='account', input_per_million_usd='0',
                               output_per_million_usd='0.00', reasoning='disabled')
        self.assertEqual(self.check(data, 'ELIGIBLE_FOR_OWNER_REVIEW')['estimated_usd'], '0')
        data['pricing']['source'] = 'UNKNOWN'
        self.assertIsNone(self.check(data)['estimated_usd'])

    def test_no_assumed_values(self):
        blank = readiness.template()
        self.assertIsNone(self.check(blank)['estimated_usd'])
        blank['quota']['limits']['rpm'] = 100
        self.assertIsNone(readiness.template()['quota']['limits']['rpm'])
        for key in evidence():
            data = evidence()
            del data[key]
            self.check(data)
            self.check(dict(data, **{key: 'UNKNOWN'}))

    def test_invalid_identity_and_clock(self):
        cases = dict(model=['gemini-latest', 'gemini-9.9-latest', 'gemini-9.9-x-latest-001',
                            'gemini-9.9-unknown', 'gemini-9.9-x alias', True],
                     model_status=['alias', 'assumed'], source=['suggested'],
                     service=['vertex-ai'], tier=['UNKNOWN'],
                     observed_at=['2026-12-28T12:00:00', '2026-12-28T11:54:59Z',
                                  '2026-12-28T12:00:01Z', '2026-12-28T12:00:00+00:60',
                                  '2026-12-32T12:00:00Z'])
        for key, values in cases.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.assertIsNone(self.check(dict(evidence(), **{key:value}))['estimated_usd'])
        with self.assertRaises(ValueError):
            readiness.assess(evidence(), now=NOW.replace(tzinfo=None))

    def test_cost_requires_bounded_reasoning_and_current_rates(self):
        for key, value in (('reasoning', 'extra'), ('source', 'unverified'),
                           ('as_of', '2026-12-27'), ('as_of', '2026-12-29')):
            data = evidence()
            data['pricing'][key] = value
            self.assertIsNone(self.check(data)['estimated_usd'])
        for key in ('input_per_million_usd', 'output_per_million_usd'):
            for bad in (False, True, float('nan'), 'NaN', 'Infinity', '1e6', '-1', '0', '1.2.3',
                        [], '0.0000000001', 0.5, 'UNKNOWN', None):
                with self.subTest(key=key, value=bad):
                    data = evidence()
                    data['pricing'][key] = bad
                    self.assertIsNone(self.check(data)['estimated_usd'])

    def test_headroom_is_never_inferred_from_limits(self):
        for unit, required in (('rpm', 3), ('input_tpm', 3072), ('rpd', 3)):
            for kind in ('limits', 'remaining'):
                for value in (required - 1, False, float(required), None, -1, 'UNKNOWN'):
                    data = evidence()
                    data['quota'][kind][unit] = value
                    self.assertEqual(self.check(data)['estimated_usd'], '0.00672')
            data = evidence()
            data['quota']['remaining'][unit] = data['quota']['limits'][unit] + 1
            self.check(data)
        for key, value in (('other_caps', None), ('other_caps', 'blocked'), ('source', 'published')):
            data = evidence()
            data['quota'][key] = value
            self.check(data)

    def test_cli_template_hold_and_malformed_record(self):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(readiness.main(['--template']), 0)
        self.assertEqual(json.loads(output.getvalue()), readiness.template())
        with TemporaryDirectory() as temp:
            path = Path(temp) / 'example.json'
            path.write_text(output.getvalue())
            with redirect_stdout(io.StringIO()):
                self.assertEqual(readiness.main([str(path)]), 1)
            for text in ('{"source":"sample","source":"sample"}', '{"quota":{"extra":"sample"}}',
                         '{"tier":NaN}', ' '*readiness.MAX_BYTES + '{}',
                         '{"pricing":"sample"}', '[{"source":"sample"}]'):
                path.write_text(text)
                messages = io.StringIO()
                with redirect_stdout(messages), redirect_stderr(messages):
                    self.assertEqual(readiness.main([str(path)]), 2)
                self.assertNotIn('sample', messages.getvalue())
