"""The viewer may check saved files but must never execute recorded candidates."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from tools import recovery_view as view


TRIAL = view.STUDY / 'trial'


class RecoveryView(unittest.TestCase):
    def test_checked_records_drive_both_timelines(self):
        with patch.object(view.subprocess, 'run', wraps=subprocess.run) as check:
            data = view.results(TRIAL)
        check.assert_called_once()
        self.assertEqual(check.call_args.args[0], [sys.executable, '-I', '-B',
                         str(view.STUDY / 'qa/verify.py'), str(TRIAL)])
        self.assertTrue(check.call_args.kwargs['capture_output'])
        self.assertTrue(check.call_args.kwargs['check'])
        for name, state, verdict, count in [('positive', 'READY_FOR_REVIEW', 'passed', 18),
                                             ('negative', 'BLOCKED', 'failed', 17)]:
            run = data[name]
            self.assertEqual(run['state'], state)
            self.assertEqual(run['attempts'], {'a': 2, 'b': 1, 'c': 1})
            self.assertEqual(run['joins'], 1)
            self.assertEqual(len(run['checks']), 18)
            self.assertEqual(sum(row['passed'] for row in run['checks']), count)
            self.assertEqual([row['test'] for row in run['checks'] if not row['passed']], run['failures'])
            self.assertEqual(run['lanes']['join'][0]['kind'], verdict)
            self.assertEqual(run['lanes']['b'][0]['end'], run['verified'])
            self.assertEqual(run['lanes']['b'][1]['begin'], run['released'])
            self.assertEqual(run['lanes']['c'][-1]['end'], run['survived'])
            self.assertEqual(run['lanes']['a'][1], dict(kind='lease', begin=run['killed'], end=run['expired']))
            phases = [run[k] for k in ('killed', 'survived', 'restarted', 'expired', 'stale',
                                      'verified', 'released', 'joined', 'end')]
            self.assertEqual(phases, sorted(phases))
            events = run['events']
            self.assertEqual([e['action'] for e in events[:3]], ['PRESENTED', 'CONFIRMED', 'CREATED'])
            self.assertIn('demo_replay', events[1]['detail'])
            self.assertEqual(events[-1]['action'], 'SECOND_JOIN_REJECTED')
            self.assertEqual([e['source'] for e in events if e['action'] == 'JOINED'], ['Queue', 'Process'])
            trace = json.loads((TRIAL / name / 'trace.json').read_bytes())
            self.assertEqual(run['mission'], trace['mission'])
            self.assertEqual(events[-1]['at'], view.utc(trace['steps'][-1]['at']))
            self.assertAlmostEqual(run['end'], trace['steps'][-1]['at'] - trace['steps'][0]['at'])

    def test_report_identifies_fixture_without_attributing_operator_consent(self):
        data = view.results(TRIAL)
        self.assertEqual(data['source'], 'fixture')
        self.assertEqual(data['scope'], json.loads((view.STUDY / 'fixture.json').read_bytes())['scope_id'])
        self.assertNotIn('approved', data)
        page = view.render(data)
        self.assertIn('This teaching fixture uses simulated approvals.', page)
        self.assertNotIn('The operator approved', page)
        self.assertNotIn('study.approved', page)

    def test_failed_independent_check_preserves_prior_output(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        trial = shutil.copytree(TRIAL, temp / 'both runs')
        (trial / 'negative/outbox/b-1.json').unlink()
        output = temp / 'report.html'
        output.write_text('prior')
        result = subprocess.run([sys.executable, '-B', view.__file__, trial, output],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('evidence check failed', result.stderr)
        self.assertEqual(output.read_text(), 'prior')

    def test_inconsistent_or_unexpected_verifier_output_is_rejected(self):
        for payload in (b'not a report', b'{"consistency":"FAIL"}',
                        b'{"consistency":"PASS","rerun":"PASS"}'):
            with self.subTest(payload=payload), patch.object(view.subprocess, 'run') as check:
                check.return_value.stdout = payload
                with self.assertRaises(ValueError):
                    view.results(TRIAL)

    def test_reject_display_records_changed_during_verification(self):
        temp = Path(self.enterContext(TemporaryDirectory()))
        trial = shutil.copytree(TRIAL, temp / 'trial')
        execute = subprocess.run

        def change(*args, **kwargs):
            check = execute(*args, **kwargs)
            (trial / 'positive/trace.json').write_text('{}')
            return check

        with patch.object(view.subprocess, 'run', side_effect=change):
            with self.assertRaisesRegex(ValueError, 'changed during verification'):
                view.results(trial)

    def test_offline_page_is_deterministic_and_embeds_only_text(self):
        data = view.results(TRIAL)
        data['positive']['events'][0]['detail'] = '</script><img src="unexpected">\u2028&'
        html = view.render(data)
        self.assertEqual(html, view.render(dict(reversed(list(data.items())))))
        self.assertNotIn('@@EVIDENCE@@', html)
        self.assertNotIn('<img', html)
        self.assertNotIn('innerHTML', html)
        self.assertNotIn('replaceChildren', html)
        self.assertIn("default-src 'none'", html)
        self.assertEqual(html.count('</script>'), 2)
        payload = html.split('<script type="application/json" id="data">')[1].split('</script>')[0]
        self.assertEqual(json.loads(payload), data)
