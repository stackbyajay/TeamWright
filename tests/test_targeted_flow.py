"""Exercise the actual 0.4.6 workflow with a toy counter and simulated transport."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.dialogue import read
from aura.engineering import digest
from aura.targeted import Study
from tests.test_feedback45 import RIGHT, WRONG, answer, write_fixture
from tools import feedback45 as flow


class TargetedFlow(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project = self.base / 'toy'
        write_fixture(self.project)
        self.study = Study(self.project)
        self.run = self.base / 'run'
        self.draft = WRONG
        self.fix = dict(cause='Missing addition.', edits=[dict(start=2, end=2, text='    return n+1')])
        self.enterContext(patch.object(flow, 'runtime'))
        self.transport = self.enterContext(patch.object(flow, 'timed_call', side_effect=self.reply))

    def reply(self, profile, body, role, deadline):
        result = answer(body, role, self.draft)
        if role == 'draft':
            result['elapsed'] = 188.85
        else:
            result['elapsed'] = 411
            result['response']['message']['content'] = json.dumps(self.fix)
        return result

    @staticmethod
    def timeout(profile, body, role, deadline):
        return dict(name=role, request=body, state='TIMEOUT', elapsed=profile['timeout']+0.004)

    def lock(self):
        scope = flow.preview(self.study)
        flow.lock(self.study, self.run, digest(scope), 'yes')
        return scope

    def allow(self, stage):
        packet = flow.inspect(self.study, self.run)
        self.assertEqual(packet['stage'], stage)
        self.assertEqual(packet['subject'], digest(packet['files']))
        flow.review(self.study, self.run, stage, packet['subject'], True, 'Reviewed toy arithmetic.')
        return packet

    def measure(self, stage):
        return flow.public(self.study, self.run, stage, trusted=True)['result']

    def start(self):
        self.lock()
        flow.generate(self.study, self.run, 'draft')
        self.allow('draft')
        return self.measure('draft')

    def finish(self):
        flow.close(self.study, self.run)
        result = flow.grade(self.study, self.run, trusted=True)
        self.assertEqual(flow.status(self.study, self.run)['action'], 'FINISHED')
        return result

    def old_run(self):
        self.study = self.project  # Original 0.4.5 controller, no targeted policy.
        self.run = self.base / 'old'
        self.start()
        self.transport.side_effect = self.timeout
        flow.generate(self.study, self.run, 'repair')
        closed = flow.close(self.study, self.run)
        self.assertFalse(closed['meter_complete'])
        self.transport.reset_mock()
        self.transport.side_effect = self.reply
        self.study = Study(self.project, self.run)
        self.run = self.base / 'new'
        return closed

    def test_repair_replaces_one_line_and_replays(self):
        self.assertEqual(self.start()['status'], 'FAIL')
        state = flow.generate(self.study, self.run, 'repair')
        self.assertEqual(state['action'], 'REVIEW')
        packet = self.allow('repair')
        self.assertEqual(packet['files'], {'inc.py': RIGHT})
        self.assertEqual(packet['changes'], self.fix['edits'])
        self.assertEqual(self.measure('repair')['status'], 'PASS')
        report = self.finish()
        self.assertEqual(report['result'], 'PASS')
        self.assertTrue(report['comparable'])
        self.assertEqual(len(report['restored']), 3)
        self.assertEqual(report['regressions'], [])
        self.assertEqual(report['diagnosis'], 'RECORDED_UNVERIFIED')
        self.assertEqual(report, flow.grade(self.study, self.run, trusted=True))
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'repair')
        self.assertEqual([c.args[2] for c in self.transport.call_args_list], ['draft', 'repair'])

    def test_import_charges_draft_and_rechecks_public_evidence(self):
        old = self.old_run()
        original = {p.name: p.read_bytes() for p in self.study.baseline.iterdir()}
        scope = self.lock()
        self.assertEqual(scope['origin']['closure'], digest(old))
        self.assertEqual(scope['origin']['charge'], old['state']['charges'][0])
        self.assertEqual(scope['allocations']['repair_seconds'], 411)
        self.assertFalse((self.run / 'draft.reserved').exists())
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'draft')
        with self.assertRaises(ValueError):
            self.measure('draft')
        self.assertEqual(self.allow('draft')['files'], {'inc.py': WRONG})
        with patch.object(flow, 'run_suite', wraps=flow.run_suite) as runner:
            result = self.measure('draft')
            self.assertEqual(result, read(self.study.baseline / 'draft-public.json')['result'])
            self.transport.assert_not_called()
            flow.generate(self.study, self.run, 'repair')
            self.assertEqual(runner.call_count, 2)
            self.assertTrue(all(c.kwargs.get('public_details') is True for c in runner.call_args_list))
        self.assertEqual(self.transport.call_args.args[0]['timeout'], 411)
        self.allow('repair')
        self.measure('repair')
        report = self.finish()
        self.assertEqual(report['result'], 'PASS')
        self.assertEqual(report['measured'], dict(input_tokens=208, output_tokens=76,
                         combined_tokens=284, calls=2, elapsed_seconds=599.85))
        self.transport.assert_called_once()
        self.assertEqual(original, {p.name: p.read_bytes() for p in self.study.baseline.iterdir()})

    def test_import_requires_intact_prior_closure(self):
        self.old_run()
        self.lock()
        path = self.study.baseline / 'closed.json'
        path.write_text(json.dumps(dict(read(path), meter_complete=True)))
        with self.assertRaises(ValueError):
            flow.inspect(self.study, self.run)
        self.transport.assert_not_called()

    def test_scope_drift_before_repair(self):
        self.start()
        (self.project / 'private/test_integrated.py').write_text('# revised contract')
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'repair')
        self.transport.assert_called_once()
        self.assertFalse((self.run / 'repair.reserved').exists())

    def test_independent_inspection_binds_reconstructed_source(self):
        self.start()
        flow.generate(self.study, self.run, 'repair')
        with patch.object(flow, 'run_suite') as runner:
            with self.assertRaises(ValueError):
                self.measure('repair')
            with self.assertRaises(ValueError):
                flow.review(self.study, self.run, 'repair', digest({'inc.py': WRONG}), True, 'Stale.')
            source = flow.inspect(self.study, self.run)['subject']
            flow.review(self.study, self.run, 'repair', source, False, 'Declined.')
            with self.assertRaises(ValueError):
                self.measure('repair')
            runner.assert_not_called()
        self.assert_ungraded('REFUSED')

    def assert_ungraded(self, state):
        report = self.finish()
        self.assertEqual(report['terminal_state'], state)
        self.assertEqual(report['result'], 'INCONCLUSIVE')
        self.assertFalse(report['comparable'])
        self.assertIsNone(report['restored'])
        self.assertIsNone(report['regressions'])
        self.assertEqual(list(report['tests']), ['draft'])
        return report

    def test_malformed_edits_are_charged_but_never_executed(self):
        self.fix['edits'][0]['end'] = 50
        self.start()
        state = flow.generate(self.study, self.run, 'repair')
        self.assertEqual(state['action'], 'CLOSE')
        with self.assertRaises(ValueError):
            flow.inspect(self.study, self.run)
        report = self.assert_ungraded('INVALID_REPLY')
        self.assertEqual(report['measured']['calls'], 2)

    def test_timeout_does_not_report_partial_totals_or_retry(self):
        self.start()
        self.transport.side_effect = self.timeout
        flow.generate(self.study, self.run, 'repair')
        self.assertIsNone(self.assert_ungraded('TIMEOUT')['measured'])
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'repair')
        self.assertEqual(self.transport.call_count, 2)

    def test_lost_draft_receipt_closes_without_retry_or_tests(self):
        self.lock()
        self.transport.side_effect = RuntimeError('worker exited')
        with self.assertRaises(RuntimeError):
            flow.generate(self.study, self.run, 'draft')
        self.assertEqual(flow.status(self.study, self.run)['action'], 'INTERRUPTED')
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'draft')
        flow.interrupt(self.study, self.run, 'draft', 'Worker lost after reservation.')
        with patch.object(flow, 'run_suite') as runner:
            report = self.finish()
            runner.assert_not_called()
        self.assertEqual(report['terminal_state'], 'INTERRUPTED')
        self.assertEqual(report['result'], 'INCONCLUSIVE')
        self.assertEqual(report['tests'], {})
        self.assertIsNone(report['measured'])
        self.transport.assert_called_once()

    def test_partial_repair_is_preserved_and_cannot_be_promoted_or_resent(self):
        self.start()
        self.transport.side_effect = RuntimeError('interrupted')
        with self.assertRaises(RuntimeError):
            flow.generate(self.study, self.run, 'repair')
        partial = self.run / 'repair.json'
        partial.write_bytes(b'{"partial":')
        self.assertEqual(flow.status(self.study, self.run)['action'], 'INTERRUPTED')
        with self.assertRaises(ValueError):
            flow.close(self.study, self.run)
        flow.interrupt(self.study, self.run, 'repair', 'Unsealed output.')
        self.assertEqual(partial.read_bytes(), b'{"partial":')
        self.assertIsNone(self.assert_ungraded('INTERRUPTED')['measured'])
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'repair')
        self.assertEqual(self.transport.call_count, 2)
        partial.write_bytes(b'{}')
        with self.assertRaises(ValueError):
            flow.status(self.study, self.run)

    def test_passing_draft_never_prompts_for_edits(self):
        self.draft = RIGHT
        self.assertEqual(self.start()['status'], 'PASS')
        with self.assertRaises(ValueError):
            flow.generate(self.study, self.run, 'repair')
        report = self.finish()
        self.assertEqual(report['result'], 'PASS')
        self.assertFalse(report['comparable'])
        self.assertEqual(report['diagnosis'], 'NOT_REQUESTED')
        self.transport.assert_called_once()
