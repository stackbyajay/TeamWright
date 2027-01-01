"""Changes to a stopped plan must go through a fresh owner decision."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from aura import dialogue
from aura.intake import rebuild
from aura.queue import Queue

PROJECT = Path(__file__).parent / 'fixtures/summary'


class Replanning(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.old, self.new = self.base/'old', self.base/'next'
        self.project = shutil.copytree(PROJECT, self.base/'source')
        dialogue.begin(self.old, self.project, cap=2, budget=80)
        dialogue.respond(self.old, 'yes', fixture=True)
        self.q = Queue(self.old/'run.db')

    def exhaust(self, name='a'):
        task = self.q.snapshot()['tasks'][name]
        self.q.fail_build(name, task['builder'], task['ticket'], 'TIMEOUT')

    def test_terminal_only_and_no_overwrite(self):
        # Budget 80 allows a serial plan. B remains runnable after A fails.
        self.exhaust()
        self.assertEqual(self.q.snapshot()['state'], 'OPEN')
        with self.assertRaisesRegex(ValueError, 'blocked'):
            dialogue.replan(self.old, self.new)
        self.assertFalse(self.new.exists())
        self.q.cancel()
        with self.assertRaisesRegex(ValueError, 'blocked'):
            dialogue.replan(self.old, self.new)
        self.assertFalse(self.new.exists())

    def block(self):
        from aura.manager import dispatch
        self.exhaust()
        dispatch(self.old)
        self.exhaust('b')
        old = self.q.snapshot()
        self.assertEqual(old['state'], 'BLOCKED')
        return old

    def test_adaptive_replan_requires_yes_and_replays_lineage(self):
        parent = self.block()
        offer = dialogue.replan(self.old, self.new, budget=60)
        self.assertEqual(parent['cap'], 1)
        self.assertEqual(offer['staffing']['cap'], 2)
        self.assertEqual(offer['revision']['parent_mission'], parent['id'])
        self.assertEqual(offer['revision']['failed_tasks'], ['a','b'])
        self.assertEqual(offer['revision']['previous_budget_minutes'], 80)
        self.assertEqual(offer['revision']['previous_attempts'], 2)
        self.assertEqual(offer['status'], 'AWAITING_CONFIRMATION')
        self.assertFalse((self.new/'outbox').exists())
        self.assertFalse((self.new/'run.db').exists())
        dialogue.respond(self.new, 'no')
        with self.assertRaises(ValueError):
            dialogue.respond(self.new, 'yes', fixture=True)
        revised = dialogue.respond(self.new, 'Allow the serial plan.', revise=True, budget=80)
        self.assertEqual(revised['revision'], offer['revision'])
        dialogue.respond(self.new, 'yes', fixture=True)
        child = Queue(self.new/'run.db').snapshot()
        self.assertEqual(child['cap'], 1)
        self.assertNotEqual(child['id'], parent['id'])
        self.assertEqual(child['plan']['scope']['revision'], offer['revision'])
        self.assertEqual(rebuild(self.project, child), child['plan'])
        self.assertEqual(self.q.snapshot(), parent)
        with self.assertRaises(ValueError):
            dialogue.replan(self.old, self.new)

    def test_infeasible_plan_never_dispatches(self):
        self.block()
        blocked = dialogue.replan(self.old, self.new, budget=1)
        self.assertEqual(blocked['status'], 'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            dialogue.respond(self.new, 'yes', fixture=True)
        self.assertFalse((self.new/'run.db').exists())

    def test_preserve_limits_require_reconfirmation_after_input_change(self):
        self.block()
        offer = dialogue.replan(self.old, self.new)
        self.assertEqual(offer['budget_minutes'], 80)
        self.assertEqual(offer['staffing']['cap'], 1)
        (self.project/'brief_build_target.md').write_text('A different target agreement.')
        reply = dialogue.respond(self.new, 'yes', fixture=True)
        self.assertIn('notice', reply)
        self.assertEqual(reply['revision'], offer['revision'])
        self.assertFalse((self.new/'run.db').exists())

    def test_distinct_destination_and_no_reusing_the_blocked_directory(self):
        saved = self.block()
        for dest in (self.old, self.old/'child', self.project/'child'):
            with self.assertRaises(ValueError):
                dialogue.replan(self.old, dest)
        self.assertFalse((self.old/'child').exists())
        self.assertFalse((self.project/'child').exists())
        self.assertEqual(self.q.snapshot(), saved)

    def test_changed_project_requires_new_decisions(self):
        self.block()
        amended = shutil.copytree(self.project, self.base/'replacement')
        design = dialogue.read(amended/'design.json')
        design['questions'] = {'limit': {'ask':'Use the new target?', 'choices':['yes','no']}}
        (amended/'design.json').write_text(json.dumps(design))
        shown = dialogue.replan(self.old, self.new, project=amended)
        self.assertEqual(shown['status'], 'NEEDS_INPUT')
        self.assertEqual(shown['answers'], {})
        with self.assertRaises(ValueError):
            dialogue.respond(self.new, 'yes')
        self.assertFalse((self.new/'run.db').exists())

    def test_retry_invalid_request_without_poisoning_destination(self):
        self.block()
        with self.assertRaises(ValueError):
            dialogue.replan(self.old, self.new, cap=0)
        self.assertFalse(self.new.exists())
        self.assertEqual(dialogue.replan(self.old, self.new, cap=2)['status'], 'AWAITING_CONFIRMATION')

    def test_revision_cannot_vanish_on_refresh_or_restatement(self):
        self.block()
        dialogue.replan(self.old, self.new)
        first = self.new/'turns/00000001.json'
        turn = dialogue.read(first)
        del turn['options']['revision']
        first.write_text(json.dumps(turn))
        with self.assertRaisesRegex(ValueError, 'replan history'):
            dialogue.respond(self.new, 'yes', fixture=True)
        self.assertEqual(len(dialogue.history(self.new)),1)
        self.assertFalse((self.new/'run.db').exists())

    def test_changed_final_brief_cannot_pass_quality_join_or_export(self):
        from aura.manager import dispatch, export
        from aura.audit import audit

        self.block()
        dialogue.replan(self.old, self.new)
        dialogue.respond(self.new, 'yes', fixture=True)
        queue = Queue(self.new/'run.db')
        brief = self.project/'brief_build_report.md'
        original = brief.read_bytes()

        def reject_drift(action, *args):
            before = queue.snapshot()
            brief.write_bytes(original + b'Changed the release contract.')
            try:
                with self.subTest(gate=action.__name__), self.assertRaises(ValueError):
                    action(*args)
            finally:
                brief.write_bytes(original)
            self.assertEqual(queue.snapshot(),before)

        for name in 'abc':
            dispatch(self.new)
            packet = dialogue.read(self.new/'outbox'/f'{name}-1.json')
            module, = packet['files']
            contents = (self.project/'reference'/module).read_text()
            handle = queue.submit(name, dict(ticket=packet['ticket'], files={module:contents}))
            if name == 'c':
                reject_drift(queue.check, name, 'quality', handle)
            self.assertEqual(queue.check(name,'quality',handle)['status'],'PASS')
        reject_drift(queue.join, 'quality')
        self.assertEqual(queue.join('quality')['status'], 'PASS')
        reject_drift(export, self.new)
        self.assertFalse((self.new/'candidate').exists())
        export(self.new)
        self.assertEqual(audit(self.project,self.new,rerun=True)['rerun'],'PASS')

    def test_no_replan_on_changed_parent_record(self):
        self.block()
        (self.old/'turns/00000001.json').write_text('{}')
        with self.assertRaises(ValueError):
            dialogue.replan(self.old, self.new)
        self.assertFalse(self.new.exists())
