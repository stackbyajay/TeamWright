"""Regression tests for grading independent revisions of one historical draft."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import review_study as study
from aura.engineering import ROOT, digest


def exercise(root):
    plan = dict(cases=[], budget=dict(stage_bytes=200, stage_ms=10))
    for i, name in enumerate(('north', 'south'), 2):
        item = dict(case=name, cohort=name, repo='example/'+name, path='size.py',
                    parent=str(i)*40, fix=str(i+2)*40)
        plan['cases'].append(item)
        public, private = root/name/'public', root/name/'private'
        public.mkdir(parents=True)
        private.mkdir()
        (public/'solution.py').write_text(f'def size(x): return x * {i}\n')
        (public/'brief.md').write_text(f'Return magnitude scaled by {i}.')
        (private/'fixed.py').write_text(f'def size(x): return abs(x) * {i}\n')
        (private/'advice.txt').write_text('Check sign before scaling.')
        (private/'provenance.json').write_text(json.dumps(item))
        (private/'LICENSE').write_text('Local test exercise')
        (private/'test_hidden.py').write_text(
            'import unittest, solution\nclass Magnitude(unittest.TestCase):\n'
            '    def test_zero(self): self.assertEqual(solution.size(0), 0)\n'
            f'    def test_negative(self): self.assertEqual(solution.size(-1), {i})\n')
    return plan


def send(task, text, worker, start, duration=1000000):
    return study.receipt(task, text, expected=task['packet_id'], worker=worker,
                         started_ns=start, finished_ns=start+duration)


class ReviewStudy(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = exercise(self.root)
        self.trace = patch.object(study.fault_trace, 'trace_solution',
                                  side_effect=lambda src, tests: {'ok':True, 'neg':'abs' in src})
        self.measure = self.trace.start()
        self.addCleanup(self.trace.stop)
        self.registry = study.freeze(self.root, self.plan, trusted=True)
        self.pin = self.registry['study_id']
        self.rows = self.build()

    def issue(self, name, arm, first=None):
        return study.packet(self.root, self.registry, name, arm, expected=self.pin,
                            first=first, first_pin=first['receipt_id'] if first else None)

    def build(self):
        rows = {}
        for item in self.plan['cases']:
            name = item['case']
            public = self.issue(name, 'first')
            original = public['starter']
            fixed = (self.root/name/'private/fixed.py').read_text()
            first = send(public, original, name, 1)
            rows[name] = {'first':first}
            for arm in ('solo','peer','guided'):
                task = self.issue(name, arm, first)
                worker = name if arm == 'solo' else name+'-'+arm
                rows[name][arm] = send(task, fixed if arm == 'guided' else original, worker, 2000000)
        return rows

    def score(self, **kwargs):
        args = dict(expected=self.pin, evidence_pin=digest(self.rows), trusted=True)
        return study.score(self.root, self.plan, self.registry, self.rows, **{**args, **kwargs})

    def change(self, arm, **values):
        entry = self.rows['north'][arm]
        entry.update(values)
        entry.pop('receipt_id')
        entry['receipt_id'] = digest(entry)

    def test_projection_and_pins(self):
        for arm in study.STAGES:
            first = self.rows['north']['first'] if arm != 'first' else None
            task = self.issue('north', arm, first)
            self.assertEqual('draft' in task, arm != 'first')
            self.assertEqual('advice' in task, arm == 'guided')
            self.assertFalse(set(task) & {'suite', 'reference', 'provenance', 'license', 'original'})
            self.assertNotIn('test_negative', json.dumps(task))
        with self.assertRaises(ValueError):
            self.issue('north', 'solo')
        with self.assertRaises(ValueError):
            self.issue('north', 'peer', self.rows['south']['first'])

    def test_two_comparisons(self):
        report = self.score()
        self.assertFalse(report['peer_leads_each'])
        self.assertEqual(report['peer_vs_solo']['ties'], 2)
        self.assertEqual(report['guided']['fixes'], 2)
        self.assertEqual(report['guided_minus_peer'], 2)
        self.assertEqual(report['cases'][0]['scores']['guided']['gained'], 1)
        self.assertNotIn('def size', json.dumps(report))
        self.assertNotIn('neg"', json.dumps(report))

    def test_time_ceiling_and_no_borrowing(self):
        self.change('guided', finished_ns=12000001)
        result = self.score()
        row = result['cases'][0]['scores']['guided']
        self.assertEqual((row['charged_ms'],row['over_cap'],row['solved']), (12,1,0))
        self.assertEqual(result['guided']['fixes'], 1)

    def test_bytes_even_for_a_correct_revision(self):
        self.change('guided', source='abs'+('é'*99))
        row = self.score()['cases'][0]['scores']['guided']
        self.assertEqual((row['failed'],row['solved'],row['over_cap']), (0,0,1))

    def test_invalid_registry_or_evidence_cannot_run(self):
        self.measure.reset_mock()
        for args in [dict(trusted=1), dict(expected='wrong'), dict(evidence_pin='wrong')]:
            with self.assertRaises(ValueError):
                self.score(**args)
        self.plan['budget']['stage_ms'] += 1
        with self.assertRaises(ValueError):
            self.score()
        self.measure.assert_not_called()

    def test_changes_in_any_case_block_all_execution(self):
        self.measure.reset_mock()
        advice = self.root/'south/private/advice.txt'
        advice.write_text('different advice')
        with self.assertRaises(ValueError):
            self.score()
        self.measure.assert_not_called()

    def test_role_aliases_across_arms_and_cases(self):
        original = deepcopy(self.rows)
        for label in ('NORTH', 'Ｎorth', 'north-peer', 'south'):
            self.rows = deepcopy(original)
            self.change('guided', worker=label)
            with self.assertRaises(ValueError):
                self.score()

    def test_changed_first_receipt_invalidates_both_reviews(self):
        self.change('first', source='different')
        with self.assertRaisesRegex(ValueError,'issued work'):
            self.score()

    def test_no_review_before_first_finishes(self):
        self.change('peer', started_ns=999999)
        with self.assertRaisesRegex(ValueError,'predates'):
            self.score()

    def test_no_dropping_cases_or_failed_arms(self):
        with self.assertRaises(ValueError):
            del self.rows['north']['solo']
            self.score()
        del self.rows['north']
        with self.assertRaises(ValueError):
            self.score()

    def test_original_and_reference_must_disagree(self):
        for answers in ({'a':True, 'b':True}, {'a':False, 'b':False}, {'a':True, 'b':False}):
            self.measure.side_effect = lambda *_, answers=answers: answers
            with self.assertRaises(ValueError):
                study.freeze(self.root, self.plan, trusted=True)

    def test_identity_and_origin(self):
        for field, value in [('case','..'), ('cohort',''), ('parent','9'*40), ('fix','old')]:
            plan = deepcopy(self.plan)
            plan['cases'][0][field] = value
            with self.assertRaises(ValueError):
                study.freeze(self.root, plan, trusted=True)
        path = self.root/'north/private/test_hidden.py'
        path.unlink()
        path.symlink_to(self.root/'south/private/test_hidden.py')
        with self.assertRaises(ValueError):
            self.score()

    def test_counts_a_new_breakage_even_without_loss_of_a_whole_solve(self):
        self.change('peer', source='partial')
        normal = self.measure.side_effect
        self.measure.side_effect = lambda src,t: ({'ok':False,'neg':True} if src=='partial'
                                                  else normal(src,t))
        outcome = self.score()
        arm = outcome['cases'][0]['scores']['peer']
        self.assertEqual((arm['lost'],arm['gained'],arm['solved']), (1,1,0))
        self.assertEqual(outcome['peer_vs_solo']['team']['regressions'], 0)

    def test_same_source_disagreement_between_arms(self):
        self.change('peer', source='shared')
        self.change('guided', source='shared')
        normal = self.measure.side_effect
        seen = iter((True, False))
        self.measure.side_effect = lambda src,t: ({'ok':True,'neg':next(seen)} if src=='shared'
                                                  else normal(src,t))
        with self.assertRaisesRegex(ValueError,'changed outcome'):
            self.score()

    def test_use_checked_bytes_for_control_replay(self):
        with patch.object(study, '_files', wraps=study._files) as load:
            self.score()
            self.assertEqual(load.call_count, 2)

    def test_post_study_counterexample_does_not_change_rank(self):
        self.change('guided', source='def size(x): return abs(x*2)')
        original = self.score()
        normal = self.measure.side_effect
        def observe(src, suite):
            if suite == 'extra':
                return {'challenge': 'abs(x*2)' not in src}
            return normal(src, suite)
        self.measure.side_effect = observe
        def probe(suite, report_id=original['report_id']):
            return study.challenge(self.root, self.plan, self.registry, self.rows, 'north', suite,
                                   expected=self.pin, evidence_pin=digest(self.rows),
                                   trusted=True, report_pin=report_id)
        result = probe('extra')
        self.assertEqual(result['status'], 'HOLD')
        self.assertFalse(result['rescored'])
        self.assertTrue(result['arms']['guided']['counterexample'])
        self.assertEqual(result['registered_report'], original['report_id'])
        self.assertEqual(original, self.score())
        with self.assertRaisesRegex(ValueError, 'report|score'):
            probe('extra', 'stale')
        with self.assertRaisesRegex(ValueError, 'new checks'):
            probe((self.root/'north/private/test_hidden.py').read_text())
        self.measure.side_effect = lambda s,t: {'challenge':False} if t == 'extra' else normal(s,t)
        with self.assertRaisesRegex(ValueError,'historical fix'):
            probe('extra')
        self.measure.side_effect = lambda s,t: {'challenge':True} if t == 'extra' else normal(s,t)
        self.assertEqual(probe('extra')['status'], 'NO_NEW_LOSS')


class StudyCommand(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.plan = self.root/'plan.json'
        self.data = exercise(self.root)
        self.plan.write_text(json.dumps(self.data))
        self.registry = self.root/'registry.json'

    def cli(self, *args, status=0):
        run = subprocess.run([sys.executable,'-BS','-m','aura','review-study',*args],
                             cwd=ROOT,capture_output=True,text=True,timeout=60)
        self.assertEqual(run.returncode, status, run.stderr)
        self.assertNotIn('Traceback',run.stderr)
        return json.loads(run.stdout) if not status else run.stderr

    def test_freeze_then_replay_from_disk(self):
        freeze = ('freeze',self.root,self.plan,'--output',self.registry)
        self.cli(*freeze,status=2)
        self.assertFalse(self.registry.exists())
        reg = self.cli(*freeze,'--trusted-code')
        self.cli(*freeze,'--trusted-code',status=2)
        rows = {}
        for name in ('north','south'):
            group = rows[name] = {}
            first = None
            for stage in study.STAGES:
                task = study.packet(self.root,reg,name,stage,expected=reg['study_id'],
                                    first=first,first_pin=first['receipt_id'] if first else None)
                file = 'private/fixed.py' if stage in ('peer','guided') else 'public/solution.py'
                worker = name if stage in ('first','solo') else name+stage
                text = (self.root/name/file).read_text()
                if not first:
                    issued = self.root/(name+'-issued.json')
                    task2 = self.cli('issue',self.root,self.registry,name,'first','--study-id',
                                     reg['study_id'],'--output',issued)
                    self.assertEqual(task, task2)
                    first = group[stage] = self.cli('record',issued,self.root/name/file,'--worker',
                        worker,'--started-ns','1','--finished-ns','1000001','--packet-id',task['packet_id'])
                else:
                    group[stage] = send(task,text,worker,2000000)
        evidence = self.root/'receipts.json'
        evidence.write_text(json.dumps(rows))
        seal = self.cli('seal',evidence)
        result = self.cli('score',self.root,self.plan,self.registry,evidence,'--study-id',
                          reg['study_id'],'--evidence-id',seal['evidence_id'],'--trusted-code')
        self.assertTrue(result['peer_leads_each'])
        self.assertEqual(result['peer_vs_solo']['team']['fixes'],2)
        self.assertEqual(result['guided_minus_peer'],0)
        self.assertEqual(result['cases'][0]['scores']['solo']['failed'],1)
