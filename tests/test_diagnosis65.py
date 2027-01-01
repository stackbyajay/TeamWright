"""Validate local recovery without live calls, provider keys or hidden inputs in prompts."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import diagnosis65 as gate, dialogue, manager, mission57, providers, queue_handoff
from aura.engineering import digest
from tools import local_recovery65 as demo

GOOD = gate.PREFIX + json.dumps(demo.GOLD)
KEY = digest(demo.GOLD)


class Data(unittest.TestCase):
    def test_exact_answer(self):
        self.assertEqual(gate.validate(GOOD+'\n', KEY), demo.GOLD)

    def test_source_is_data(self):
        for text in ('import os', GOOD+'\npass', GOOD+' # extra', GOOD+'\n\n',
                     GOOD+'; x=1', GOOD.replace('1','True'), GOOD.replace('1','1.0')):
            with self.assertRaises(ValueError):
                gate.parse(text)

    def test_duplicate_diagnosis(self):
        with self.assertRaises(ValueError):
            gate.parse(GOOD.replace('{','{"cause":"B",'))

    def test_reject_unknown_fields(self):
        with self.assertRaises(ValueError):
            gate.parse(gate.PREFIX + json.dumps(dict(demo.GOLD, verified=True)))

    def test_historical_misses_have_no_credit(self):
        for label in ('plain','measured'):
            with self.assertRaises(ValueError):
                gate.validate(gate.PREFIX+json.dumps(demo.REPLAYS[label]), KEY)

    def setUp(self):
        self.final = {'test_integrated.py':mission57.MARKER+json.dumps(dict(demo.prior.CASE, diagnosis=KEY))}
        self.files = {k+'.py':v for k,v in demo.ORIGINAL.items()}
        self.files.update({'diagnosis.py':GOOD,'block_peaks.py':demo.REFERENCE})

    def test_changed_diagnosis_prevents_integration(self):
        self.files['diagnosis.py'] = GOOD.replace('"probe": 3','"probe": 1')
        result = {'status':'PASS'}
        mission57.enforce(result,self.final,{'all':self.files})
        self.assertEqual(result['status'], 'BLOCKED')

    def test_diagnosis_is_not_a_fourth_function_score(self):
        report = mission57.evaluate(self.final, {'all':self.files})
        self.assertEqual(report['passed'], 15)
        self.assertEqual(report['total'], 15)
        self.assertEqual(report['candidate'], digest(self.files))
        self.assertEqual(report['block_usage']['status'], 'PASS')
        self.assertNotIn('diagnosis', report['parts'])
        join = dict(evaluation57=report)
        mission57.check_saved(join,self.final,self.files)
        for key in ('passed','total'):
            bad = deepcopy(join)
            bad['evaluation57'][key] = 15.0
            with self.assertRaises(ValueError):
                mission57.check_saved(bad,self.final,self.files)
        for filename in self.files:
            files = self.files.copy()
            del files[filename]
            bad = deepcopy(join)
            bad['evaluation57']['candidate'] = digest(files)
            with self.assertRaises(ValueError):
                mission57.check_saved(bad,self.final,files)

    def test_duplicate_owner(self):
        with self.assertRaises(ValueError):
            mission57.evaluate(self.final,{'all':self.files,'dup':{'diagnosis.py':GOOD}})

    def test_ignored_helper_fails_join_despite_full_numeric_result(self):
        self.files['block_peaks.py'] = demo.REFERENCE.replace(
            'peak_pos(chunk)', '(peak_pos(chunk) if i==0 else chunk.index(max(chunk,key=abs)))')
        report = mission57.evaluate(self.final, {'all':self.files})
        self.assertEqual(report['passed'], 15)
        self.assertEqual(report['status'], 'BLOCKED')
        self.assertEqual(report['block_usage']['reason'], 'PEAK_COVERAGE')


class Recovery(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(providers, '_request', side_effect=AssertionError('offline test')))

    def test_verifier_blocks_both_saved_diagnoses_before_repair(self):
        for label in ('plain','measured'):
            path = self.home/label
            report = demo.trial(path,demo.REPLAYS[label])
            self.assertEqual(report['state'], 'BLOCKED')
            self.assertEqual(report['pickups'], ['a','b','c'])
            self.assertFalse((path/'run/outbox/d-1.json').exists())

    def test_reference_handoff_and_independent_audit(self):
        report = demo.trial(self.home,demo.GOLD)
        self.assertEqual(report['state'], 'READY_FOR_REVIEW')
        self.assertEqual(report['pickups'], ['a','b','c','d'])
        self.assertEqual(report['audit'], 'PASS')
        self.assertEqual(report['methods'], 25)
        self.assertFalse(report['live_credit'])
        packet = dialogue.read(self.home/'seen-block_peaks.py.json')
        self.assertNotIn(KEY,json.dumps(packet))
        self.assertEqual(set(packet['files']), {'block_peaks.py'})
        self.assertIn('diagnosis.py',packet['brief'])

    def test_weak_private_test_cannot_release_repair(self):
        original = demo.make_project
        def weaken(project,store):
            original(project,store)
            (project/'private/test_diagnosis.py').write_text(demo.SUITE)
        with patch.object(demo, 'make_project', side_effect=weaken):
            report = demo.trial(self.home, demo.REPLAYS['plain'])
        self.assertEqual(report['state'],'BLOCKED')
        self.assertFalse(report['repair_dispatched'])

    def test_changed_handoff_and_missing_dependency(self):
        q = demo.start(self.home, demo.GOLD)
        root = self.home/'run'
        with demo.prior._local(self.home):
            plan = q.snapshot()['plan']
            gate.check_plan(plan)
            for task, remove in [('c','a'), ('d','b'), ('d','c')]:
                bad = deepcopy(plan)
                bad['jobs'][task]['needs'].remove(remove)
                with self.assertRaises(ValueError):
                    gate.check_plan(bad)
            self.assertEqual(demo.step(self.home,q,'c')['status'],'PASS')
            manager.dispatch(root)
            ref = queue_handoff.prepare(root,'d')
            (root/'proposals/c-1.json').write_text('{}')
            with self.assertRaises(ValueError):
                queue_handoff.consume(root,'d',ref['id'])
            self.assertFalse((self.home/'seen-block_peaks.py.json').exists())
