"""End-to-end workforce checks using only the trusted local summary fixture."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import (accountability, dialogue, knowledge, manager, onboarding, providers,
                  resource, routing, worker, workforce)
from aura.audit import audit
from aura.queue import Queue


SOURCE = Path(__file__).parent / 'fixtures' / 'summary'
PROJECT = 'builds'
MEMBER = 'primary'
FACT = 'Count passing builds only.'
QUESTION = 'Which builds count?'
APPLICATION = dict(kind='application', question='How many count?',
                   input='pass,fail,pass', answer='2')
TRANSFER = 'Check the inclusive threshold before release.'


def offline(packet, profile):
    """Return a reviewed reference or a deliberately failing local test case."""
    if packet['ticket'] == 'planning-only':
        return dict(ticket=packet['ticket'], files={'plan.json':'{"answers":["passing","2"]}'})
    name, = packet['files']
    text = (SOURCE / 'reference' / name).read_text()
    if profile['model'] == 'incorrect' and name == 'build_log.py':
        text = 'def count(text): return 0\n'
    return dict(ticket=packet['ticket'], files={name:text})


class Workforce(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.store = self.home / 'workforce.sqlite'
        self.enterContext(patch.dict(os.environ, AURA_WORKFORCE=str(self.store)))
        self.enterContext(patch.object(resource, '_directory', return_value=self.home))
        self.enterContext(patch.object(providers, '_request', side_effect=AssertionError('offline only')))
        self.config = dict(kind='custom', model='first', adapter=__name__+':offline')
        workforce.create(self.store)
        with workforce.connection(self.store, write=True) as db:
            self.member = workforce.enrol(db, PROJECT, MEMBER, routing.describe(self.config, ['counting']))
            for key, text, visibility in [('policy', FACT, 'public'), ('history', 'Manager only.', 'private')]:
                row = knowledge.propose(db, PROJECT, key, 'decision', text,
                                        author='author', source='Private source.', visibility=visibility)
                knowledge.review(db, row['id'], 'reviewer')
            self.exam(db)
        self.proof = self.induct()

    def exam(self, db):
        onboarding.exam(db, PROJECT, [dict(question=QUESTION, answer='passing'),APPLICATION],
                        author='trainer', reviewer='reviewer')

    def induct(self):
        with patch.object(providers, '_custom', wraps=providers._custom) as adapter:
            receipt = onboarding.check(self.store, PROJECT, MEMBER, self.config, approved=True)
        packet, _ = adapter.call_args.args
        request = json.loads(packet['brief'])
        self.assertEqual(set(request), {'questions', 'knowledge'})
        self.assertEqual(request['questions'], [QUESTION, 'How many count? Input: pass,fail,pass'])
        self.assertIn(FACT, request['knowledge'])
        self.assertNotIn('Manager only.', str(packet))
        self.assertNotIn('Private source.', str(packet))
        self.assertEqual(receipt['status'], 'PASS')
        self.assertEqual(receipt['identity']['mode'], 'FIXTURE')
        return receipt['id']

    def switch(self, model):
        self.config = dict(self.config, model=model)
        with workforce.connection(self.store, write=True) as db:
            self.member = workforce.enrol(db, PROJECT, MEMBER, routing.describe(self.config, ['counting']),
                                          previous=self.member['id'])
            self.assertIsNone(onboarding.ready(db, PROJECT, MEMBER))

    def prepare(self):
        spec = dialogue.read(SOURCE / 'design.json')
        spec['routing'] = dict(needs={row['module']:['counting'] for row in spec['contracts']})
        with workforce.connection(self.store) as db:
            return workforce.prepare(db, PROJECT, spec)

    def offer(self, name):
        folder = self.home / name
        project = shutil.copytree(SOURCE, folder / 'project')
        run = folder / 'run'
        spec = self.prepare()
        self.assertNotIn('Manager only.', str(spec))
        self.assertNotIn('Private source.', str(spec))
        self.assertNotIn(QUESTION, str(spec))
        (project / 'design.json').write_text(json.dumps(spec))
        shown = dialogue.begin(run, project)
        return project, run, shown

    def start(self, name):
        project, run, shown = self.offer(name)
        self.assertEqual(shown['status'], 'AWAITING_CONFIRMATION')
        dialogue.respond(run, 'yes', fixture=True)
        return project, Queue(run / 'run.db')

    def generate(self, q, task):
        path = q.path.parent / 'proposals' / (task+'-1.json')
        worker.generate(q, q.snapshot(), task, self.config, path, profile=MEMBER)
        return dialogue.read(path)

    def review(self, q, task):
        manager.dispatch(q.path.parent)
        answer = self.generate(q, task)
        handle = q.submit(task, answer, worker='provider-'+task)
        return q.check(task, 'quality', handle)['status']

    def capture(self, q):
        with workforce.connection(self.store, write=True) as db:
            return accountability.capture(db, q.path.parent)

    def certify(self):
        project, q = self.start('first')
        run = q.path.parent
        for name in 'abc':
            self.assertEqual(self.review(q, name), 'PASS')
        self.assertEqual(q.join('quality')['status'], 'PASS')
        manager.export(run)
        with self.assertRaises(ValueError):
            workforce.certify(self.store, project, run)
        self.assertEqual(self.prepare()['routing']['records'], [])
        records = workforce.certify(self.store, project, run, trusted=True)['records']
        self.assertEqual({r['task'] for r in records}, set('abc'))
        self.assertEqual({r['mode'] for r in records}, {'FIXTURE'})
        self.assertCountEqual(self.prepare()['routing']['records'], records)
        return project, q

    def add_global_policy(self):
        with workforce.connection(self.store, write=True) as db:
            row = knowledge.propose(db, '*', 'policy', 'standard', 'Count every build.',
                                    author='editor', source='Test procedure')
            knowledge.review(db, row['id'], 'reviewer')
        return row['id']

    def test_conflict_blocks_planning_exam_and_old_assignment_until_resolved(self):
        _, q = self.start('active')
        manager.dispatch(q.path.parent)
        uid = self.add_global_policy()
        with self.assertRaisesRegex(ValueError, 'conflicting public guidance.*policy'):
            self.prepare()
        with workforce.connection(self.store, write=True) as db:
            self.assertIsNone(onboarding.ready(db, PROJECT, MEMBER))
            with self.assertRaisesRegex(ValueError, 'conflicting public guidance'):
                self.exam(db)
        with patch.object(providers, 'propose') as call, self.assertRaises(ValueError):
            self.generate(q, 'a')
        call.assert_not_called()
        self.assertNotIn('worker', q.snapshot()['tasks']['a'])
        with workforce.connection(self.store, write=True) as db:
            knowledge.retire(db, uid, 'reviewer', reason='Project instructions govern the count.')
            self.assertIsNone(onboarding.ready(db, PROJECT, MEMBER))
            self.exam(db)
        self.assertNotEqual(self.induct(), self.proof)
        self.assertEqual(self.prepare()['management']['brief'], [FACT])

    def test_legacy_exam_and_sealed_plan_cannot_bypass_conflict(self):
        self.add_global_policy()
        # Reproduce the pre-guard data through the original approval paths.
        with patch.object(knowledge, 'conflicting_topics', return_value=[]):
            with workforce.connection(self.store, write=True) as db:
                self.exam(db)
            spec = self.prepare()
        with self.assertRaisesRegex(ValueError, 'conflicting public guidance'):
            workforce.validate(spec['management'], spec['routing'])
        with patch.object(onboarding, '_ask') as call, self.assertRaises(ValueError):
            onboarding.check(self.store, PROJECT, MEMBER, self.config, approved=True)
        call.assert_not_called()

    def test_conflict_during_onboarding_makes_the_result_stale(self):
        def change(*args):
            self.add_global_policy()
            return 'MATCH'
        with patch.object(onboarding, '_ask', side_effect=change):
            record = onboarding.check(self.store, PROJECT, MEMBER, self.config, approved=True)
        self.assertEqual((record['status'], record['reason']), ('FAIL', 'STALE'))

    def test_changed_guidance_after_pickup_never_reaches_provider(self):
        _, q = self.start('pickup')
        manager.dispatch(q.path.parent)
        path = q.path.parent / 'proposals' / 'a-1.json'
        with patch.object(providers, 'propose') as call, self.assertRaisesRegex(
                ValueError, 'conflicting public guidance'):
            worker.generate(q, q.snapshot(), 'a', self.config, path, profile=MEMBER,
                            on_pickup=self.add_global_policy)
        call.assert_not_called()
        self.assertFalse(path.exists())
        self.assertEqual(q.snapshot()['tasks']['a']['attempt'], 1)

    def test_switch_keeps_reviewed_brief_and_original_audit_but_needs_new_evidence(self):
        project, original = self.certify()
        history = self.capture(original)
        self.switch('replacement')
        _, draft, shown = self.offer('unavailable')
        self.assertEqual(shown['status'], 'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            dialogue.respond(draft, 'yes', fixture=True)
        self.assertFalse((draft / 'run.db').exists())
        self.assertNotEqual(self.proof, self.induct())
        self.assertEqual(self.prepare()['routing']['records'], [])
        _, new = self.start('replacement')
        packet = dialogue.read(new.path.parent / 'outbox' / 'a-1.json')
        self.assertIn(FACT, packet['brief'])
        self.assertNotIn(QUESTION, str(packet))
        self.assertNotIn('Manager only.', str(packet))
        self.assertEqual(worker.assigned(new.snapshot(), 'a')['mode'], 'TRIAL')
        self.assertEqual(self.review(new, 'a'), 'PASS')
        new.cancel()
        self.capture(new)
        self.assertEqual(self.capture(original), history)
        with workforce.connection(self.store) as db:
            first, second = accountability.summary(db, PROJECT)['members'][MEMBER]
        self.assertEqual((first['model'], first['epoch'], first['verified']), ('first', 1, 3))
        self.assertEqual((second['model'], second['epoch'], second['verified']), ('replacement', 2, 1))
        with patch.dict(os.environ, AURA_WORKFORCE=''):
            self.assertEqual(audit(project, original.path.parent)['consistency'], 'PASS')
        self.switch('first')
        self.induct()
        self.assertEqual(self.prepare()['routing']['records'], [])

    def test_restore_requires_the_qualifications_used_by_the_assignment(self):
        before = self.home / 'before.sqlite'
        after = self.home / 'after.sqlite'
        workforce.backup(self.store, before)
        _, original = self.certify()
        record = self.capture(original)
        workforce.backup(self.store, after)
        with workforce.connection(after) as db:
            self.assertEqual(accountability.summary(db, PROJECT)['records'], [record])
            self.assertEqual(onboarding.ready(db, PROJECT, MEMBER), self.proof)
        _, new = self.start('qualified')
        self.assertTrue(worker.assigned(new.snapshot(), 'a')['evidence'])
        with patch.dict(os.environ, AURA_WORKFORCE=str(before)), patch.object(providers, 'propose') as call:
            with self.assertRaises(ValueError):
                self.generate(new, 'a')
            call.assert_not_called()
            self.assertNotIn('worker', new.snapshot()['tasks']['a'])
        with patch.dict(os.environ, AURA_WORKFORCE=str(after)):
            self.assertEqual(self.review(new, 'a'), 'PASS')
        with patch.dict(os.environ, AURA_WORKFORCE=str(before)):
            with self.assertRaises(ValueError):
                new.claim('b', 'engineer-b')
            self.assertEqual(new.snapshot()['tasks']['b']['attempt'], 0)
        with workforce.connection(self.store, write=True) as db:
            db.execute('DELETE FROM qualifications WHERE id=(SELECT max(id) FROM qualifications)')
        with self.assertRaises(ValueError):
            self.prepare()
        with self.assertRaises(ValueError):
            workforce.backup(self.store, self.home / 'damaged.sqlite')

    def test_cancellation_keeps_a_completed_negative_review_in_the_denominator(self):
        self.switch('incorrect')
        self.induct()
        _, q = self.start('cancel')
        self.assertEqual(self.review(q, 'a'), 'FAIL')
        q.cancel()
        from aura.progress import progress
        report = progress(q.path.parent)
        self.assertEqual(report['groups']['chief']['blockers'], [])
        self.assertEqual(report['programme']['teams']['chief']['blockers'], [])
        self.assertEqual(report['issues'], [])
        self.assertIsNone(report['tasks']['a']['owner'])
        self.assertEqual(report['tasks']['a']['stage'], 'CANCELLED')
        self.assertEqual(self.capture(q)['outcome'], 'CANCELLED')
        with workforce.connection(self.store) as db:
            report = accountability.summary(db, PROJECT)
        for row in (report['members'][MEMBER][0], report['managers']['engineering'][0]):
            self.assertEqual((row['planned'], row['failed'], row['cancelled']), (3, 1, 2))
            self.assertEqual((row['reviewed'], row['review_pass_fraction']), (1, 0))

    def test_rebind_between_offer_and_confirmation_or_before_pickup(self):
        _, pending, _ = self.offer('pending')
        _, q = self.start('claimed')
        from aura.progress import progress
        self.assertIn('a',progress(q.path.parent)['supervision']['ready'])
        previous = self.config
        self.switch('replacement')
        board = progress(q.path.parent)['supervision']
        self.assertNotIn('a',board['ready'])
        self.assertIn('a',board['admission_holds'])
        self.assertIn('employee',board['next_action'])
        self.induct()
        with self.assertRaises(ValueError):
            dialogue.respond(pending, 'yes', fixture=True)
        self.assertFalse((pending / 'run.db').exists())
        with patch.object(providers, 'propose') as call, self.assertRaises(ValueError):
            worker.generate(q, q.snapshot(), 'a', previous, q.path.parent / 'proposals' / 'a-1.json',
                            profile=MEMBER)
        call.assert_not_called()
        self.assertNotIn('worker', q.snapshot()['tasks']['a'])

    def test_reviewed_handoff_survives_departure_and_rehire(self):
        with workforce.connection(self.store, write=True) as db:
            with self.assertRaises(ValueError):
                workforce.leave(db, PROJECT, MEMBER, previous=self.member['id'])
            item = knowledge.propose(db, PROJECT, 'transfer', 'handoff', TRANSFER,
                                     author=MEMBER, source='Build result', employee_id=MEMBER, epoch=1)
            knowledge.review(db, item['id'], 'reviewer')
            left = workforce.leave(db, PROJECT, MEMBER, previous=self.member['id'])
            self.assertEqual(left['handoff'], item['id'])
            self.member = left
            self.exam(db)
        self.switch('first')
        self.assertEqual(self.member['epoch'], 3)
        self.assertNotEqual(self.induct(), self.proof)
        _, q = self.start('return')
        self.assertIn(TRANSFER, dialogue.read(q.path.parent / 'outbox' / 'a-1.json')['brief'])

    def test_model_only_update_preserves_specialist_role_in_cli_and_api(self):
        parser = ArgumentParser()
        workforce.add_cli(parser.add_subparsers(required=True))
        config = self.home / 'providers.toml'
        config.write_text('[profiles.helper]\nkind="custom"\nmodel="three"\nadapter="tests.test_workforce50:offline"\n')
        with workforce.connection(self.store, write=True) as db:
            first = workforce.enrol(db, PROJECT, 'helper', routing.describe(dict(self.config, model='one'), []),
                                    role='specialist')
            second = workforce.enrol(db, PROJECT, 'helper', routing.describe(dict(self.config, model='two'), []),
                                     previous=first['id'])
            self.assertEqual(second['role'], 'specialist')
        args = parser.parse_args(['workforce', 'enrol', str(self.store), PROJECT, 'helper',
                                  '--previous', second['id'], '--config', str(config)])
        self.assertEqual(args.handler(args)['role'], 'specialist')
