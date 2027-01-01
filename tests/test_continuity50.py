"""Offline continuity checks across changed briefs, interrupted checks and restored stores."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import accountability, dialogue, knowledge, onboarding, resource, routing, workforce
from aura.engineering import digest
from aura.queue import Queue


QUESTIONS = [dict(question='What is the clock frequency?', answer='24 MHz')]


def answer(packet, profile):
    """A trusted local adapter that only handles this one induction packet."""
    assert packet['ticket'] == 'planning-only'
    assert json.loads(packet['brief']) == {
        'knowledge': ['Use SI units.', 'Use a 24 MHz clock.'],
        'questions': [QUESTIONS[0]['question']]}
    value = '24 mHz' if profile['model'] == 'wrong-unit' else '24 MHz'
    return dict(ticket=packet['ticket'], files={'plan.json': json.dumps(dict(answers=[value]))})


class Continuity(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(resource, '_directory', return_value=self.home))
        self.path = self.home/'registry.sqlite'
        self.config = dict(kind='custom', model='clock-fixture', adapter=__name__+':answer')
        self.profile = routing.describe(self.config, ['counting'])
        workforce.create(self.path)
        with workforce.connection(self.path, write=True) as db:
            self.publish(db, '*', 'units', 'Use SI units.')
            self.publish(db, 'audio', 'clock', 'Use a 24 MHz clock.')
            self.exam(db)

    def publish(self, db, scope, key, text, visibility='public'):
        row = knowledge.propose(db, scope, key, 'decision', text, author='author',
                                visibility=visibility, source='internal notes')
        return knowledge.review(db, row['id'], 'reviewer')['id']

    def exam(self, db, project='audio'):
        return onboarding.exam(db, project, QUESTIONS, author='trainer', reviewer='verifier')

    def enrol(self, path=None, profile=None):
        with workforce.connection(path or self.path, write=True) as db:
            return workforce.enrol(db, 'audio', 'eva', profile or self.profile)

    def check(self, config=None):
        return onboarding.check(self.path, 'audio', 'eva', config or self.config, approved=True)

    def ready(self, path=None):
        with workforce.connection(path or self.path) as db:
            return onboarding.ready(db, 'audio', 'eva')

    def test_org_guidance_and_private_notes_do_not_make_a_project_exam(self):
        with workforce.connection(self.path, write=True) as db:
            self.publish(db, 'other', 'internal', 'Private note.', visibility='private')
            with self.assertRaises(ValueError):
                self.exam(db, 'other')

    def test_answers_preserve_case_of_engineering_units(self):
        wrong = dict(self.config, model='wrong-unit')
        self.enrol(profile=routing.describe(wrong, ['counting']))
        self.assertEqual(self.check(wrong)['reason'], 'INCORRECT')
        self.assertIsNone(self.ready())

    def test_fixture_fingerprint_does_not_override_kind_or_model(self):
        for change in (dict(kind='ollama'), dict(model='other-model')):
            with self.subTest(change=change):
                copy = self.home/next(iter(change))
                workforce.backup(self.path, copy)
                self.enrol(copy, dict(self.profile, **change))
                with patch(__name__+'.answer') as adapter, self.assertRaises(ValueError):
                    onboarding.check(copy, 'audio', 'eva', self.config, approved=True)
                adapter.assert_not_called()
                with workforce.connection(copy) as db:
                    self.assertEqual([e['status'] for e in onboarding._events(db)], ['EXAM'])

    def test_retiring_new_guidance_does_not_restore_an_old_pass(self):
        self.enrol()
        proof = self.check()['id']
        with workforce.connection(self.path, write=True) as db:
            self.publish(db, 'other', 'clock', 'Use 4 MHz.')
            self.publish(db, 'audio', 'notes', 'Keep this private.', visibility='private')
            before = knowledge.snapshot(db, 'audio')
        self.assertEqual(self.ready(), proof)
        with workforce.connection(self.path, write=True) as db:
            uid = self.publish(db, 'audio', 'temporary', 'Use a prescaler.')
        self.assertIsNone(self.ready())
        with workforce.connection(self.path, write=True) as db:
            knowledge.retire(db, uid, 'reviewer', reason='Prescaler removed.')
            after = knowledge.snapshot(db, 'audio')
        self.assertEqual(before['public'], after['public'])
        self.assertNotEqual(before['generation'], after['generation'])
        self.assertIsNone(self.ready())
        with self.assertRaises(ValueError):
            self.check()
        with workforce.connection(self.path, write=True) as db:
            self.exam(db)
        self.assertEqual(self.check()['status'], 'PASS')
        self.assertNotEqual(self.ready(), proof)

    def test_org_update_and_withdrawal_during_induction_is_stale(self):
        self.enrol()
        original = answer

        def revise(packet, profile):
            with workforce.connection(self.path, write=True) as db:
                uid = self.publish(db, '*', 'temporary', 'Check all clock frequencies.')
                knowledge.retire(db, uid, 'reviewer', reason='Withdrawing this rule.')
            return original(packet, profile)

        with patch(__name__+'.answer', side_effect=revise):
            self.assertEqual(self.check()['reason'], 'STALE')
        self.assertIsNone(self.ready())

    def test_interruption_survives_backup_without_restoring_a_pass(self):
        self.enrol()
        self.assertEqual(self.check()['status'], 'PASS')
        with patch(__name__+'.answer', side_effect=SystemExit), self.assertRaises(SystemExit):
            self.check()
        copy = self.home/'copy'
        workforce.backup(self.path, copy)
        self.assertIsNone(self.ready(copy))
        with workforce.connection(copy) as db:
            self.assertEqual(onboarding._events(db)[-1]['status'], 'STARTED')

    def test_truncated_journals_cannot_be_published_as_a_backup(self):
        self.enrol()
        proof = self.check()['id']
        for table in ('knowledge_events', 'onboarding_events', 'employees'):
            with self.subTest(table=table):
                copy = self.home/table
                workforce.backup(self.path, copy)
                self.assertEqual(self.ready(copy), proof)
                with workforce.connection(copy, write=True) as db:
                    db.execute(f'DELETE FROM {table} WHERE seq=(SELECT MAX(seq) FROM {table})')
                target = self.home/'invalid'
                with self.assertRaises(ValueError):
                    workforce.backup(copy, target)
                self.assertFalse(target.exists())

    def design(self, **policy):
        source = Path(__file__).parent/'fixtures/summary'
        project = shutil.copytree(source, self.home/'project')
        spec = dialogue.read(project/'design.json')
        spec['routing'] = dict(needs={t['module']: ['counting'] for t in spec['contracts']})
        spec['management'] = dict(project_id='audio', **policy)
        with workforce.connection(self.path) as db:
            return project, workforce.prepare(db, 'audio', spec)

    def test_same_named_project_cannot_import_another_organisations_lessons(self):
        self.enrol()
        self.check()
        lesson = dict(project_id='audio', module='*', outcome='LATE', reason='Private review.',
                      missed='Startup delay.', change='Reserve time.', source='demo_replay',
                      mode='FIXTURE', record=digest('observation'))
        _, spec = self.design(lessons=[dict(lesson, snapshot=digest(lesson))])
        other = self.home/'other.sqlite'
        workforce.create(other)
        self.enrol(other)
        with workforce.connection(other) as db, self.assertRaises(ValueError):
            workforce.prepare(db, 'audio', spec)

    def test_divergent_restore_cannot_credit_a_different_employee_binding(self):
        restored = self.home/'restored.sqlite'
        workforce.backup(self.path, restored)
        first = self.enrol()
        second = self.enrol(restored, routing.describe(self.config, ['unrelated']))
        self.assertEqual(first['epoch'], second['epoch'])
        self.assertEqual(first['fingerprint'], second['fingerprint'])
        self.assertNotEqual(first['id'], second['id'])
        self.assertEqual(self.check()['status'], 'PASS')
        project, spec = self.design()
        (project/'design.json').write_text(json.dumps(spec))
        run = self.home/'run'
        with patch.dict(os.environ, AURA_WORKFORCE=str(self.path)):
            dialogue.begin(run, project)
            dialogue.respond(run, 'yes', fixture=True)
            Queue(run/'run.db').cancel()
        with workforce.connection(self.path, write=True) as db:
            self.assertEqual(accountability.capture(db, run)['attribution'], 'BOUND')
        with workforce.connection(restored, write=True) as db:
            with self.assertRaisesRegex(ValueError, 'employee history'):
                accountability.capture(db, run)
            self.assertEqual(accountability.summary(db, 'audio')['records'], [])
