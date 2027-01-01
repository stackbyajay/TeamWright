"""Bounded advice may cross into one fresh owner-approved corrective mission."""
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

from aura import coaching, dialogue
from aura.intake import rebuild
from aura.queue import Queue


PROJECT = Path(__file__).parent / 'fixtures/summary'
ADVICE = dict(task='b', module='build_target', manager='engineering',
              engineer='engineer-b', message='Keep Boolean flags out of the target count.',
              steps=[{'do':'Require the target to have integer type.', 'check':1},
                     {'do':'Check negative and fractional targets separately.', 'check':1}])


def script(packet, profile):
    decision = dict(action='correct',message=ADVICE['message'],steps=ADVICE['steps'])
    return dict(ticket=packet['ticket'], files={'plan.json':json.dumps(decision)})


class CorrectiveDelegation(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project = shutil.copytree(PROJECT,base/'source')
        self.old, self.new = base/'old',base/'new'
        dialogue.begin(self.old,self.project)
        dialogue.respond(self.old,'yes',fixture=True)
        self.q = Queue(self.old/'run.db')
        for name in 'ab':
            task = self.q.snapshot()['tasks'][name]
            self.q.fail_build(name,task['builder'],task['ticket'],'INVALID_PROPOSAL')
        profile = dict(kind='custom',model='fixture',adapter='tests.test_corrective_delegation:script')
        result = coaching.coach(self.old,'engineering','b',profile)
        self.advice = dict(ADVICE,ref=result['ref'])
        self.parent = self.q.snapshot()
        self.assertEqual(self.parent['state'],'BLOCKED')

    def offer(self):
        return dialogue.replan(self.old,self.new,correction=self.advice['ref'])

    def change(self, fn):
        path = self.project/'design.json'
        spec = dialogue.read(path)
        fn(spec)
        path.write_text(json.dumps(spec))

    def test_fresh_yes_only_with_advice_for_one_original_target(self):
        shown = self.offer()
        self.assertEqual(shown['revision']['correction'],self.advice)
        self.assertEqual(shown['status'],'AWAITING_CONFIRMATION')
        self.assertFalse((self.new/'run.db').exists())
        self.assertFalse((self.new/'outbox').exists())
        dialogue.respond(self.new,'yes, with changes')
        with self.assertRaises(ValueError):
            dialogue.respond(self.new,'yes',fixture=True)
        revised = dialogue.respond(self.new,'Keep the engineering team.',revise=True,cap=2)
        self.assertEqual(revised['revision'],shown['revision'])
        dialogue.respond(self.new,'yes',fixture=True)
        fresh = Queue(self.new/'run.db').snapshot()
        self.assertNotEqual(self.parent['id'],fresh['id'])
        self.assertEqual(fresh['plan'],rebuild(self.project,fresh))
        self.assertEqual(fresh['plan']['scope']['revision']['correction'],self.advice)
        for name in 'ab':
            old = dialogue.read(self.old/f'outbox/{name}-1.json')
            packet = dialogue.read(self.new/f'outbox/{name}-1.json')
            self.assertNotEqual(packet['ticket'],old['ticket'])
            for key in ('files','instructions','public_tests'):
                self.assertEqual(old[key],packet[key])
            ctx = json.loads(packet['brief'].splitlines()[1])
            prior = json.loads(old['brief'].splitlines()[1])
            if name=='a':
                self.assertNotIn(ADVICE['message'],packet['brief'])
                self.assertEqual(ctx['assignment'],prior['assignment'])
                continue
            hint = ctx['assignment'].pop('advisory_correction')
            self.assertEqual(hint,{k:ADVICE[k] for k in ('message','steps')})
            self.assertEqual(ctx['assignment'],prior['assignment'])
            self.assertNotIn(self.advice['ref'],packet['brief'])
            self.assertNotIn(self.parent['id'],packet['brief'])
        self.assertEqual(self.q.snapshot(),self.parent)

    def test_wrong_reference_branch_or_authority_refused(self):
        for change in (dict(ref='other'),dict(task='a'),dict(task='c'),dict(manager='chief'),
                       dict(manager='quality'),dict(engineer='engineer-a'),dict(module='build_log')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                with patch('aura.coaching.correction_for',return_value=dict(self.advice,**change)):
                    self.offer()
            self.assertFalse(self.new.exists())

    def test_target_criteria_tests_and_brief_cannot_change(self):
        for file in ('base/build_target.py','brief_build_target.md','public/test_build_target.py',
                     'private/test_build_target.py','private/test_integrated.py'):
            path = self.project/file
            prior = path.read_bytes()
            path.write_bytes(prior+b'\n# changed\n')
            with self.subTest(file=file), self.assertRaisesRegex(ValueError,'correction'):
                self.offer()
            self.assertFalse(self.new.exists())
            path.write_bytes(prior)
        self.change(lambda s:s['contracts'][1].update(check='Allow fractional values.'))
        with self.assertRaisesRegex(ValueError,'correction'):
            self.offer()

    def test_changed_consumer_handoff_refused(self):
        self.change(lambda s:s['contracts'][0].update(reads=['counts']))
        with self.assertRaisesRegex(ValueError,'correction'):
            self.offer()

    def test_adding_a_team_changes_the_direct_manager(self):
        def add_module(spec):
            spec['contracts'].append(dict(module='render_report',reads=['report'],produces='display',
                                          check='Render the build verdict.',risk='standard'))
            spec['limits']['total_output_tokens'] = 4096
        self.change(add_module)
        for name in ('base/build_report.py','brief_build_report.md',
                     'public/test_build_report.py','private/test_build_report.py'):
            shutil.copyfile(self.project/name,self.project/name.replace('build_report','render_report'))
        _,report = dialogue.prepare(self.project)
        self.assertEqual(report['work']['b']['manager'],'engineering-1')
        with self.assertRaisesRegex(ValueError,'owner'):
            self.offer()
        self.assertFalse(self.new.exists())

    def test_drift_before_revision_or_confirmation_rejected(self):
        self.offer()
        self.change(lambda s:s['contracts'][1].update(risk='standard'))
        with self.assertRaisesRegex(ValueError,'correction'):
            dialogue.respond(self.new,'yes',fixture=True)
        with self.assertRaisesRegex(ValueError,'correction'):
            dialogue.respond(self.new,'Keep the original checks.',revise=True)
        self.assertFalse((self.new/'run.db').exists())
        self.assertFalse((self.new/'outbox').exists())

    def test_unrelated_refresh_keeps_the_binding_and_requests_yes_again(self):
        first = self.offer()
        (self.project/'brief_build_log.md').write_text('Revise a different module.')
        refreshed = dialogue.respond(self.new,'yes',fixture=True)
        self.assertIn('notice',refreshed)
        self.assertEqual(first['revision'],refreshed['revision'])
        self.assertFalse((self.new/'run.db').exists())

    def test_changed_correction_does_not_survive_confirmation(self):
        self.offer()
        path = self.new/'turns/00000001.json'
        turn = dialogue.read(path)
        turn['presentation']['revision']['correction']['steps'][0]['check'] = 9
        path.write_text(json.dumps(turn))
        with self.assertRaisesRegex(ValueError,'replan history'):
            dialogue.respond(self.new,'yes',fixture=True)
        self.assertFalse((self.new/'run.db').exists())

    def test_lock_rebuild_cannot_silently_drop_delegation(self):
        self.offer()
        dialogue.respond(self.new,'yes',fixture=True)
        saved = Queue(self.new/'run.db').snapshot()
        del saved['plan']['scope']['agreement']['delegation_version']
        with self.assertRaisesRegex(ValueError,'delegation'):
            rebuild(self.project,saved)

    def test_goal_outcome_and_consumer_contract_drift_refused(self):
        spec = self.project/'design.json'
        original = spec.read_bytes()
        for update in (lambda s:s.update(goal='Use a weekly average.'),
                       lambda s:s.update(outcome='Count in thousands of builds.'),
                       lambda s:s['contracts'][0].update(check='Apply a strict threshold.')):
            self.change(update)
            with self.assertRaisesRegex(ValueError,'correction'):
                self.offer()
            self.assertFalse(self.new.exists())
            spec.write_bytes(original)

    def test_confirm_same_decisions_again_before_using_correction(self):
        self.change(lambda s:s.update(questions={'unit':dict(ask='In which units?',
                                                          choices=['builds','thousands'])}))
        self.old = self.old.parent/'with-unit'
        dialogue.begin(self.old,self.project,answers={'unit':'builds'})
        dialogue.respond(self.old,'yes',fixture=True)
        q = Queue(self.old/'run.db')
        for name in 'ab':
            task = q.snapshot()['tasks'][name]
            q.fail_build(name,task['builder'],task['ticket'],'INVALID_PROPOSAL')
        profile = dict(kind='custom',model='fixture',adapter='tests.test_corrective_delegation:script')
        self.advice = coaching.coach(self.old,'engineering','b',profile)
        self.assertEqual(self.offer()['status'],'NEEDS_INPUT')
        with self.assertRaisesRegex(ValueError,'correction'):
            dialogue.respond(self.new,'Change units.',revise=True,answers={'unit':'thousands'})
        self.assertFalse((self.new/'run.db').exists())
        dialogue.respond(self.new,'Keep units.',revise=True,answers={'unit':'builds'})
        dialogue.respond(self.new,'yes',fixture=True)
        self.assertEqual(Queue(self.new/'run.db').snapshot()['state'],'OPEN')

    def test_revision_note_cannot_replace_the_outcome_used_by_the_manager(self):
        parent = self.old.parent/'revised-parent'
        dialogue.begin(parent,self.project)
        original = 'Treat each individual log entry as one build.'
        dialogue.respond(parent,original,revise=True)
        dialogue.respond(parent,'yes',fixture=True)
        q = Queue(parent/'run.db')
        for name in 'ab':
            task = q.snapshot()['tasks'][name]
            q.fail_build(name,task['builder'],task['ticket'],'INVALID_PROPOSAL')
        profile = dict(kind='custom',model='fixture',adapter='tests.test_corrective_delegation:script')
        fix = coaching.coach(parent,'engineering','b',profile)
        shown = dialogue.replan(parent,self.new,correction=fix['ref'])
        self.assertEqual(shown['restatement'],original)
        changed = 'Accept negative targets instead.'
        again = dialogue.respond(self.new,changed,revise=True,cap=2)
        self.assertEqual(again['restatement'],original)
        self.assertEqual(again['lead_update'],changed)
        self.assertIn('without',again['prompt'])
        dialogue.respond(self.new,'yes',fixture=True)
        packet = dialogue.read(self.new/'outbox/b-1.json')
        self.assertIn(original,packet['brief'])
        self.assertNotIn(changed,packet['brief'])
        saved = Queue(self.new/'run.db').snapshot()
        self.assertEqual(saved['plan'],rebuild(self.project,saved))
