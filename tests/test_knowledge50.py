"""Approved memory survives replacements, retirement, restarts and concurrent edits."""
from argparse import ArgumentParser
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import knowledge as k
from aura.engineering import digest


class Knowledge(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'organisation.sqlite'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        organisation = patch.object(k, '_organisation', return_value='offline-test-organisation')
        self.organisation = organisation.start()
        self.addCleanup(organisation.stop)
        k.init(self.db)

    def draft(self, **changes):
        data = dict(scope='audio', key='width', kind='decision', text='Use 24 bits.',
                    author='anna', source='private-source')
        return k.propose(self.db, **dict(data, **changes))['id']

    def publish(self, **changes):
        uid = self.draft(**changes)
        k.review(self.db, uid, 'qa')
        return uid

    def view(self):
        return k.snapshot(self.db, 'audio')

    def test_snapshot_is_current_reviewed_and_project_scoped(self):
        baseline = self.view()
        pending = self.draft(text='Draft only.')
        self.assertEqual(self.view(), baseline)
        k.review(self.db, pending, 'qa', approve=False)
        self.assertEqual(self.view(), baseline)
        self.publish(scope='radio', key='other', text='Other project data.')
        self.assertEqual(self.view(), baseline)
        first = self.publish(scope='*', kind='standard', text='Check invalid inputs.')
        second = self.publish()
        view = self.view()
        self.assertEqual([x['id'] for x in view['public']], [first, second])
        self.assertNotIn('private-source', json.dumps(view))
        self.assertEqual(view['revision'], digest(view['public']))
        self.assertEqual([x['id'] for x in k.snapshot(self.db, 'fresh')['public']], [first])
        with self.assertRaises(ValueError):
            k.snapshot(self.db, '*')

    def test_private_updates_cannot_change_public_guidance(self):
        self.publish()
        private = self.publish(key='limits', visibility='private', text='Sensitive review.')
        before = self.view()
        self.publish(key='limits', visibility='private', prior=private, text='Updated review.')
        after = self.view()
        self.assertEqual(before['public'], after['public'])
        self.assertEqual(before['revision'], after['revision'])
        self.assertEqual(after['private'][0]['text'], 'Updated review.')
        self.assertNotIn('review.', json.dumps(after['public']))

    def test_author_and_reviewer_must_differ(self):
        uid = self.draft()
        for label in ('anna','ANNA',' Anna','',None):
            with self.subTest(label=label), self.assertRaises(ValueError):
                k.review(self.db, uid, label)
        with self.assertRaises(ValueError):
            k.review(self.db, uid, 'qa', approve=1)
        self.assertFalse(self.view()['public'])
        k.review(self.db, uid, 'qa')
        with self.assertRaises(ValueError):
            k.review(self.db, uid, 'editor')
        with self.assertRaises(ValueError):
            k.retire(self.db, uid, 'ANNA', reason='Request withdrawal.')

    def test_revision_requires_matching_topic_and_prior(self):
        original = self.publish()
        for change in ({}, {'scope':'other','prior':original}, {'kind':'lesson','prior':original},
                       {'prior':original,'visibility':'private'}, {'prior':'f'*64}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.draft(**change)
        next_id = self.draft(prior=original, text='Use 16 bits.')
        self.assertEqual(self.view()['public'][0]['id'],original)
        k.review(self.db, next_id, 'reviewer')
        self.assertNotIn('24 bits', json.dumps(self.view()))
        self.assertEqual(self.view()['public'][0]['text'], 'Use 16 bits.')
        with self.assertRaises(ValueError):
            k.retire(self.db, original, 'lead', reason='Retire old record.')

    def test_conflicts_are_reviewed_public_topics_in_the_selected_project_only(self):
        self.publish(scope='*', key='units', text='Use ms.')
        self.publish(scope='radio', key='units', text='Use ns.')
        self.publish(key='units', visibility='private', text='Private observation.')
        self.draft(key='UNITS', text='Pending direction.')
        self.assertEqual(k.conflicting_topics(self.view()['public']), [])
        other = k.snapshot(self.db, 'radio')
        self.assertEqual(k.conflicting_topics(other['public']), ['units'])
        self.assertEqual(len(other['public']), 2)
        self.assertEqual(len(k.history(self.db, 'radio', 'units')), 2)

    def test_compatible_overlap_and_reviewed_replacement(self):
        self.publish(scope='*', key='Width', text='Keep 24 bits.')
        local = self.publish(key='width', text='Keep 24 bits.')
        self.assertEqual(k.conflicting_topics(self.view()['public']), [])
        change = self.draft(key='width', prior=local, text='Keep 16 bits.')
        self.assertEqual(k.conflicting_topics(self.view()['public']), [])
        k.review(self.db, change, 'qa')
        self.assertEqual(k.conflicting_topics(self.view()['public']), ['width'])
        self.publish(prior=change, text='Keep 24 bits.')
        self.assertEqual(k.conflicting_topics(self.view()['public']), [])

    def test_diagnostic_preserves_case_sensitive_values_and_hides_text(self):
        for key in ('scale', 'rate'):
            self.publish(scope='*', key=key, text='Use mW.')
            self.publish(key=key, text='Use MW.')
        self.db.commit()
        parser = ArgumentParser()
        k.add_cli(parser.add_subparsers())
        args = parser.parse_args(['knowledge', 'show', str(self.path), 'audio'])
        from contextlib import nullcontext
        with patch('aura.workforce.connection', return_value=nullcontext(self.db)):
            view = args.handler(args)
        self.assertEqual(view['conflicting_topics'], ['rate', 'scale'])
        self.assertNotIn('private', view)
        with self.assertRaisesRegex(ValueError, 'conflicting public guidance') as error:
            k.require_consistent(view['public'])
        self.assertNotIn('mW', str(error.exception))
        self.assertNotIn('MW', str(error.exception))

    def test_history_survives_retirement_and_restart(self):
        uid=self.publish()
        pending=self.draft(prior=uid, text='Use 20 bits.')
        k.retire(self.db,uid,'reviewer',reason='Obsolete format.')
        with self.assertRaises(ValueError):
            k.review(self.db,pending,'qa')
        self.db.commit()
        with closing(sqlite3.connect(self.path)) as other:
            k.init(other)
            self.assertFalse(k.snapshot(other,'audio')['public'])
            events = k.history(other,'audio','width')
            self.assertEqual([e['action'] for e in events],['propose','approve','propose','retire'])
            self.assertEqual(events[-1]['data']['reason'],'Obsolete format.')
            self.assertFalse(k.history(other,'radio','width'))
        with self.assertRaises(ValueError):
            self.draft()

    def test_two_reviewers_one_winning_successor(self):
        original=self.publish()
        variants=[self.draft(prior=original,text=f'Width {n}') for n in (12, 15)]
        self.db.commit()

        def approve(uid):
            with closing(sqlite3.connect(self.path)) as conn, conn:
                conn.execute('BEGIN IMMEDIATE')
                try:
                    return k.review(conn,uid,'other')['id']
                except ValueError as exc:
                    if 'stale proposal' not in str(exc):
                        raise
                    return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(approve,variants))
        self.assertEqual(results.count(None),1)
        self.assertIn(self.view()['public'][0]['id'], results)

    def test_overflow_requires_explicit_consolidation(self):
        for i in range(12):
            self.publish(key=f'module{i}')
        before=self.view()
        self.publish(scope='radio')
        draft=self.draft(scope='*')
        with self.assertRaises(ValueError):
            k.review(self.db, draft, 'qa')
        self.assertEqual(self.view(),before)
        k.retire(self.db,before['public'][0]['id'],'qa',reason='Combined matching decisions.')
        k.review(self.db, draft, 'qa')
        self.assertEqual(len(self.view()['public']),12)

    def test_malformed_fields_do_not_consume_events(self):
        for change in ({'scope':''},{'text':'TBD'},{'scope':22},{'text':'x'*513},{'text':'one\ntwo'},
                       {'author':'someone else'},{'kind':'unknown'},{'source':' '},
                       {'visibility':'secret'},{'epoch':1},{'key':'../outside'}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.draft(**change)
        self.assertFalse(k.history(self.db,'audio','width'))

    def test_journal_edit_and_truncation_detected(self):
        self.publish()
        self.db.commit()
        for sql in ("UPDATE knowledge_events SET body=replace(body,'24 bits','20 bits')",
                    "DELETE FROM knowledge_events WHERE seq=2",
                    "DELETE FROM knowledge_head",
                    "UPDATE knowledge_events SET body='{}' WHERE seq=1"):
            with self.subTest(sql=sql), self.assertRaises(ValueError):
                self.db.execute(sql)
                self.view()
            self.db.rollback()
        self.assertEqual(self.view()['public'][0]['text'],'Use 24 bits.')

    def test_copied_journal_cannot_supply_another_organisation(self):
        self.publish()
        self.organisation.return_value='another-organisation'
        with self.assertRaises(ValueError):
            self.view()

    def test_outer_transaction_can_rollback_knowledge_edit(self):
        before=self.view()
        self.db.commit()
        self.db.execute('BEGIN IMMEDIATE')
        self.publish()
        self.assertTrue(self.view()['public'])
        self.db.rollback()
        self.assertEqual(self.view(),before)

    def test_handoff_must_match_current_employee_and_epoch(self):
        active=dict(epoch=3,active=True)
        data=dict(kind='handoff',employee_id='anna',epoch=3)
        with patch.object(k, '_member', return_value=active):
            for change in (dict(scope='*'),dict(author='someone'), dict(epoch=True),dict(epoch=4),
                           dict(visibility='private'),dict(employee_id=None)):
                with self.subTest(change=change), self.assertRaises(ValueError):
                    self.draft(**dict(data,**change))
            pending=self.draft(**data)
            self.assertFalse(k.handed_off(self.db,'audio','anna',3))
            active['epoch']=4
            with self.assertRaises(ValueError):
                k.review(self.db,pending,'qa')
            active.update(epoch=3,active=False)
            with self.assertRaises(ValueError):
                k.review(self.db,pending,'qa')
            active['active']=True
            k.review(self.db,pending,'qa')
            active.update(epoch=4,active=True)
            self.assertTrue(k.handed_off(self.db,'audio','anna',3))
            for scope, person, epoch in (('audio','anna',4),('radio','anna',3),('audio','jo',3)):
                self.assertFalse(k.handed_off(self.db,scope,person,epoch))
            self.assertEqual(self.view()['public'][0]['author'],'anna')
            k.retire(self.db,pending,'qa',reason='Obsolete after migration.')
            self.assertFalse(k.handed_off(self.db,'audio','anna',3))


class KnowledgeIntegration(TestCase):
    def test_reopen_after_handoff_departure_and_rehire(self):
        from aura import workforce as w, routing
        with TemporaryDirectory() as tmp:
            dbpath = Path(tmp)/'company.sqlite'
            w.create(dbpath)
            profile=routing.describe(dict(kind='custom', model='local', adapter='tools.check_team49:offline'),
                                     ['audio'])
            with w.connection(dbpath,write=True) as db:
                hired = w.enrol(db,'audio','jay',profile)
            parser=ArgumentParser()
            k.add_cli(parser.add_subparsers(required=True))

            def call(operation, *items):
                args=parser.parse_args(['knowledge',operation,str(dbpath),*items])
                return args.handler(args)

            proposal=call('propose','audio','jay_transfer','handoff','--employee-id','jay','--epoch','1',
                          '--author','jay','--text','Stereo passed. Review interleaved ordering next.',
                          '--source','test-run-17')
            with w.connection(dbpath,write=True) as db, self.assertRaises(ValueError):
                w.leave(db,'audio','jay',previous=hired['id'])
            call('review', proposal['id'],'--reviewer','quality')
            private=call('propose','audio','history','lesson','--author','lead','--text','Private lesson.',
                         '--source','test-run-17','--visibility','private')
            call('review',private['id'],'--reviewer','quality')
            with w.connection(dbpath,write=True) as db:
                left=w.leave(db,'audio','jay',previous=hired['id'])
                self.assertEqual(left['handoff'],proposal['id'])
                updated = routing.describe(dict(kind='custom', model='replacement',
                                                adapter='tools.check_team49:offline'), ['audio'])
                replacement=w.enrol(db,'audio','jay',updated,previous=left['id'])
            public=call('show','audio')
            self.assertNotIn('private', public)
            self.assertEqual(public['public'][0]['id'],proposal['id'])
            self.assertEqual(len(call('history','audio','jay_transfer')),2)
            self.assertEqual(call('show','audio','--private')['private'][0]['id'], private['id'])
            with w.connection(dbpath,write=True) as db, self.assertRaises(ValueError):
                w.leave(db,'audio','jay',previous=replacement['id'])
            call('retire',proposal['id'],'--reviewer','quality','--reason','Migrated to newer guidance.')
            self.assertEqual(call('show','audio')['public'],[])
