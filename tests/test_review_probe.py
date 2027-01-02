"""Exercise advisory test-first review without changing registered scores."""
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import fault_trace as trace, review_probe as review, review_study as study
from aura.engineering import ROOT, digest
from tests.test_review_study import exercise, send


CHECK = """import solution, unittest
class Edge(unittest.TestCase):
    def test_boundary(self):
        self.assertEqual(solution.size(-2),4)
"""


class ReviewProbe(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        plan = exercise(self.root)
        plan['budget']['stage_bytes'] = 180
        self.good = (self.root/'north/private/fixed.py').read_text()
        self.bad = (self.root/'north/public/solution.py').read_text()
        self.base = self.enterContext(patch.object(trace, 'trace_solution',
            side_effect=lambda src, suite: {'zero': True, 'negative': 'abs' in src}))
        self.probes = self.enterContext(patch.object(trace, 'trace_probe',
            side_effect=lambda src, suite, **kw: {'boundary': 'abs' in src}))
        self.reg = study.freeze(self.root, plan, trusted=True)
        self.key = self.reg['study_id']
        self.prepare()

    def prepare(self, draft=None, revision=None, reviewer='legit', arm='peer', suite=CHECK,
                start=2000000, fix_start=4000000, duration=1000000):
        self.arm = arm
        initial = study.packet(self.root, self.reg, 'north', 'first', expected=self.key)
        self.first = send(initial, draft or self.bad, 'original', 1)
        self.packet = study.packet(self.root, self.reg, 'north', arm, expected=self.key,
                                   first=self.first, first_pin=self.first['receipt_id'])
        self.test = review.probe(self.packet, suite, trusted=True, packet_id=self.packet['packet_id'],
                                 worker=reviewer, started_ns=start, finished_ns=start+1000000)
        self.rev = self.record(revision or self.good, reviewer, fix_start, duration)
        self.flags = dict(study_id=self.key, first_id=self.first['receipt_id'],
                          probe_id=self.test['probe_id'], revision_id=self.rev['receipt_id'], trusted=True)
        self.base.reset_mock()
        self.probes.reset_mock()

    def record(self, source, worker, start, duration=1000000):
        return review.record_revision(self.packet, source, probe_id=self.test['probe_id'],
                                      packet_id=self.packet['packet_id'], worker=worker,
                                      started_ns=start, finished_ns=start+duration)

    def run_review(self, **flags):
        return review.resolve(self.root, self.reg, 'north', self.arm, self.first, self.test, self.rev,
                              **{**self.flags, **flags})

    def test_verified_fix_retains_pins_and_charges_probe_gap_and_revision(self):
        row = self.run_review()
        self.assertEqual(row['status'], 'REPAIRED')
        self.assertEqual(row['review_ms'], 3)
        self.assertEqual(row['total_ms'], 4)
        self.assertEqual(row['total_bytes'], len((CHECK+self.good+self.bad).encode()))
        self.assertTrue(row['confirmed'])
        self.assertNotIn('solution.', json.dumps(row))
        self.assertNotIn('negative', json.dumps(row))
        self.assertFalse(row['rescored'])
        self.assertEqual(row['probe_id'], self.test['probe_id'])

    def test_green_control_and_no_speculative_edit(self):
        self.prepare(draft=self.good)
        self.assertEqual(self.run_review()['status'], 'NO_FAILURE_OBSERVED')
        self.prepare(draft=self.good, revision=self.good+' ')
        self.assertIn('edit_without_reproduction', self.run_review()['reasons'])

    def test_guided_and_self_review_bind_different_packets(self):
        self.prepare(arm='guided')
        self.assertEqual(self.run_review()['arm'], 'guided')
        self.arm = 'peer'
        with self.assertRaisesRegex(ValueError, 'issued work'):
            self.run_review()
        self.prepare(arm='solo', reviewer='original')
        self.assertEqual(self.run_review()['arm'], 'solo')

    def test_probe_misses_registered_failure(self):
        self.probes.side_effect = lambda *a, **k: {'clean': True}
        self.prepare(revision=self.bad)
        result = self.run_review()
        self.assertTrue(result['missed'])
        self.assertEqual(result['status'], 'HOLD')
        self.assertIn('registered_failure', result['reasons'])

    def test_bad_probe_rejects_known_fix(self):
        self.probes.side_effect = lambda *a, **k: {'bad': False}
        self.prepare(draft=self.good)
        row = self.run_review()
        self.assertIn('probe_rejects_reference', row['reasons'])
        self.assertFalse(row['confirmed'])
        self.assertFalse(row['missed'])

    def test_no_fix_or_partial_fix_never_earns_repair(self):
        self.prepare(revision=self.bad)
        row = self.run_review()
        self.assertEqual(row['status'], 'HOLD')
        self.assertTrue(row['confirmed'])
        self.assertIn('probe_failure', row['reasons'])
        self.prepare(revision='partial abs')
        self.base.side_effect = lambda src, suite: {'zero': 'partial' not in src, 'negative': 'abs' in src}
        row = self.run_review()
        self.assertEqual(row['regressions'], 1)
        self.assertIn('registered_regression', row['reasons'])

    def test_budget_includes_utf8_and_time_between_phases(self):
        self.prepare(suite=CHECK+'é'*20)
        self.assertIn('over_budget', self.run_review()['reasons'])
        self.prepare(fix_start=11000001)
        self.assertIn('over_budget', self.run_review()['reasons'])
        self.prepare(fix_start=11000000)
        self.assertFalse(self.run_review()['over_budget'])

    def test_timing_is_ordered(self):
        for bad in [dict(start=1000000), dict(fix_start=2999999)]:
            self.prepare(**bad)
            with self.assertRaisesRegex(ValueError, 'precede'):
                self.run_review()
            self.probes.assert_not_called()

    def test_aliases_and_reviewer_substitution(self):
        for who in ['ORIGINAL', 'ｏriginal']:
            self.prepare(reviewer=who)
            with self.assertRaisesRegex(ValueError, 'reviewer'):
                self.run_review()
        self.prepare()
        self.rev = self.record(self.good, 'other', 4000000)
        with self.assertRaisesRegex(ValueError, 'reviewer'):
            self.run_review(revision_id=self.rev['receipt_id'])

    def test_pins_and_trust_checked_before_execution(self):
        for key in self.flags:
            with self.assertRaises(ValueError):
                self.run_review(**{key: 1 if key=='trusted' else 'stale'})
        (self.root/'north/private/fixed.py').write_text('changed')
        with self.assertRaisesRegex(ValueError, 'project'):
            self.run_review()
        self.base.assert_not_called()
        self.probes.assert_not_called()

    def test_reported_results_are_reproduced(self):
        self.test['observed']['boundary'] = True
        self.test.pop('probe_id')
        self.test['probe_id'] = digest(self.test)
        with self.assertRaisesRegex(ValueError, 'issued probe'):
            self.run_review(probe_id=self.test['probe_id'])
        self.rev = self.record(self.good, 'legit', 4000000)
        with self.assertRaisesRegex(ValueError, 'reproduce'):
            self.run_review(probe_id=self.test['probe_id'], revision_id=self.rev['receipt_id'])

    def test_historical_control_must_still_fail_for_the_same_methods(self):
        self.base.side_effect = lambda src, suite: {'zero': True, 'negative': True}
        with self.assertRaisesRegex(ValueError, 'starter drift'):
            self.run_review()
        self.probes.assert_not_called()

    def test_legacy_receipt_cannot_bypass_probe_binding(self):
        self.rev = send(self.packet, self.good, 'legit', 4000000)
        with self.assertRaisesRegex(ValueError, 'issued probe'):
            self.run_review(revision_id=self.rev['receipt_id'])
        self.probes.assert_not_called()

    def test_immutable_inputs_for_replay(self):
        original = self.base.side_effect
        def change(src, checks):
            (self.root/'north/private/fixed.py').write_text('other')
            return original(src, checks)
        self.base.side_effect = change
        with patch.object(study, '_files', wraps=study._files) as load:
            self.assertEqual(self.run_review()['status'], 'REPAIRED')
            self.assertEqual(load.call_count, 1)

    def test_identical_draft_cannot_change_outcome(self):
        self.prepare(draft=self.good)
        self.probes.side_effect = [{'ok': True}, {'ok': True}, {'ok': False}]
        with self.assertRaisesRegex(ValueError, 'changed outcome'):
            self.run_review()

    def test_different_method_sets_block(self):
        self.probes.side_effect = [{'one': True}, {'two': True}, {'one': True}]
        with self.assertRaisesRegex(ValueError, 'inventory'):
            self.run_review()

    def test_require_review_packet_and_new_test(self):
        task = study.packet(self.root, self.reg, 'north', 'first', expected=self.key)
        for trusted in [True, 1]:
            with self.assertRaises(ValueError):
                review.probe(task, CHECK, trusted=trusted, packet_id=task['packet_id'],
                             worker='worker', started_ns=1, finished_ns=2)
        self.probes.assert_not_called()
        self.prepare(suite=(self.root/'north/private/test_hidden.py').read_text())
        with self.assertRaisesRegex(ValueError, 'independent'):
            self.run_review()


class RealProbes(TestCase):
    def test_unrelated_exceptions_and_untested_failures_are_not_findings(self):
        for body in ['raise RuntimeError()', 'raise AssertionError()', 'self.assertTrue(False)',
                     'solution.size(1)\n        self.fail("unrelated")']:
            suite = CHECK.replace('self.assertEqual(solution.size(-2),4)', body)
            with self.assertRaises(ValueError):
                trace.trace_probe('def size(x):return x', suite)

    def test_teardown_failure_is_not_a_finding(self):
        suite = CHECK+"    def tearDown(self): self.assertTrue(False)\n"
        with self.assertRaises(ValueError):
            trace.trace_probe("def size(x): return abs(x)*2", suite)

    def test_reference_error_is_a_control_disagreement(self):
        source = 'def size(x): raise TypeError()'
        with self.assertRaises(ValueError):
            trace.trace_probe(source, CHECK)
        self.assertEqual(set(trace.trace_probe(source, CHECK, control=True).values()), {False})

    def test_small_suite_limit_before_execution(self):
        extra = ''.join(f'    def test_more{i}(self): pass\n' for i in range(8))
        with patch.object(trace.trial_sandbox, 'run') as runner, self.assertRaises(ValueError):
            trace.trace_probe('def size(x):return x', CHECK+extra)
        runner.assert_not_called()

    def test_cli_roundtrip_and_failing_revision(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        plan = exercise(root)
        reg = study.freeze(root, plan, trusted=True)
        pin = reg['study_id']
        issue = study.packet(root, reg, 'north', 'first', expected=pin)
        first = send(issue, issue['starter'], 'author', 1)
        task = study.packet(root, reg, 'north', 'peer', first=first, expected=pin,
                            first_pin=first['receipt_id'])
        (root/'test.py').write_text(CHECK)
        for name, value in [('r',reg), ('task',task), ('first',first)]:
            (root/name).write_text(json.dumps(value))
        def cli(*args, code=0):
            p = subprocess.run([sys.executable, '-BS', '-m', 'aura', 'review-study', *args],
                               cwd=ROOT, capture_output=True, text=True, timeout=30)
            self.assertEqual(p.returncode, code, p.stderr)
            self.assertNotIn('Traceback', p.stderr)
            return json.loads(p.stdout) if code != 2 else None
        probe = ('probe', root/'task', root/'test.py', '--packet-id', task['packet_id'],
                 '--worker','worker','--started-ns','2000000','--finished-ns','3000000',
                 '--output', root/'probe')
        cli(*probe, code=2)
        report = cli(*probe, '--trusted-code')
        cli(*probe, '--trusted-code', code=2)
        for code, source in [(0, (root/'north/private/fixed.py').read_text()), (1, first['source'])]:
            (root/'candidate.py').write_text(source)
            revision = cli('record', root/'task', root/'candidate.py', '--worker','worker',
                           '--packet-id',task['packet_id'], '--probe-id',report['probe_id'],
                           '--started-ns','4000000','--finished-ns','5000000')
            (root/'revision').write_text(json.dumps(revision))
            r = cli('resolve', root, root/'r', 'north', 'peer', root/'first', root/'probe',
                    root/'revision','--study-id',pin,'--first-id',first['receipt_id'],
                    '--probe-id',report['probe_id'],'--revision-id',revision['receipt_id'],
                    '--trusted-code',code=code)
            self.assertEqual(r['status'], 'HOLD' if code else 'REPAIRED')
