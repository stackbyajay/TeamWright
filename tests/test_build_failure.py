"""Offline coverage for attempts that never produce a proposal."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aura.audit import audit
from aura.engineering import load_project
from aura.queue import Queue
from tests.test_engineering import checks, example, proposal
from tests.test_queue import mission


class BuildFailure(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.q = Queue(self.root/'run.db')

    def test_only_active_builder_can_fail_current_ticket(self):
        self.q.create(mission(), attempt_limit=2)
        ticket = self.q.claim('a', 'builder')['ticket']
        before = self.q.snapshot()
        for actor, token, reason in [('quality', ticket, 'TIMEOUT'),
                                     ('builder', 'stale', 'TIMEOUT'),
                                     ('builder', ticket, 'PASS')]:
            with self.subTest(actor=actor, token=token, reason=reason):
                with self.assertRaises(ValueError):
                    self.q.fail_build('a', actor, token, reason)
                self.assertEqual(self.q.snapshot(), before)
        self.q.fail_build('a', 'builder', ticket, 'REQUEST_FAILED')
        retry = self.q.claim('a', 'builder')['ticket']
        self.assertNotEqual(ticket, retry)
        with self.assertRaises(ValueError):
            self.q.fail_build('a', 'builder', ticket, 'TIMEOUT')
        self.q.submit('a', dict(proposal(), ticket=retry))
        with self.assertRaises(ValueError):
            self.q.fail_build('a', 'builder', retry, 'TIMEOUT')
        self.assertEqual(self.q.snapshot()['tasks']['a']['state'], 'SUBMITTED')

    def test_failure_releases_capacity_without_a_review(self):
        self.q.create(mission(two=True), cap=1, attempt_limit=2)
        ticket = self.q.claim('a', 'alice')['ticket']
        with self.assertRaisesRegex(ValueError, 'cap'):
            self.q.claim('b', 'bob')
        self.q.fail_build('a', 'alice', ticket, 'TIMEOUT')
        self.q.claim('b', 'bob')
        tasks = self.q.snapshot()['tasks']
        self.assertEqual(tasks['b']['state'], 'BUILDING')
        task = tasks['a']
        self.assertEqual((task['state'], task['attempt']), ('QUEUED', 1))
        self.assertIsNone(task['ticket'])
        self.assertIsNone(task['until'])
        self.assertEqual(task['history'], [])
        self.assertEqual(task['contributors'], [])

    def test_failed_builds_exhaust_budget(self):
        self.q.create(mission(), attempt_limit=2)
        expected = []
        for attempt, reason in enumerate(('REQUEST_FAILED', 'INVALID_PROPOSAL'), 1):
            ticket = self.q.claim('a', 'builder')['ticket']
            self.q.fail_build('a', 'builder', ticket, reason)
            expected.append((attempt, ticket, reason))
        with self.assertRaises(ValueError):
            self.q.claim('a', 'builder')
        state = self.q.snapshot()
        self.assertEqual(state['state'], 'BLOCKED')
        self.assertEqual(state['tasks']['a']['state'], 'BLOCKED')
        self.assertEqual([(e['attempt'], e['ticket'], e['failure']) for e in state['events']
                          if e['action'] == 'BUILD_FAILED'], expected)

    def test_retry_passes_audit_but_altered_failure_does_not(self):
        project = self.root/'project'
        for directory in ('base', 'public', 'private'):
            (project/directory).mkdir(parents=True)
        job = example()
        (project/'mission.json').write_text(json.dumps(dict(
            goal='Double x', tasks=[dict(id='a', module='total', needs=[])])))
        (project/'brief_total.md').write_text(job['brief'])
        (project/'base/total.py').write_text(job['files']['total.py'])
        for kind in ('public', 'private'):
            (project/kind/'test_total.py').write_text(job[kind]['test_total.py'])
        (project/'private/test_integrated.py').write_text(checks(9)['test_total.py'])

        self.q.create(load_project(project), attempt_limit=2)
        first = self.q.claim('a', 'builder')['ticket']
        self.q.fail_build('a', 'builder', first, 'INVALID_PROPOSAL')
        retry = self.q.claim('a', 'builder')['ticket']
        reply = dict(proposal(), ticket=retry)
        handle = self.q.submit('a', reply)
        self.assertEqual(self.q.check('a', 'quality', handle)['status'], 'PASS')
        self.assertEqual(self.q.join('quality')['status'], 'PASS')
        (self.root/'candidate').mkdir()
        (self.root/'candidate/total.py').write_text(reply['files']['total.py'])
        record = self.root/'evidence.json'
        record.write_text(json.dumps(self.q.snapshot()))
        self.assertEqual(audit(project, self.root, rerun=True)['rerun'], 'PASS')

        for field, value in [('builder', 'quality'), ('ticket', retry),
                             ('failure', 'PASS'), ('attempt', 2), ('reused_ticket', retry),
                             ('reused_ticket', ''), ('attempt', True)]:
            with self.subTest(field=field):
                state = self.q.snapshot()
                failure = next(e for e in state['events'] if e['action'] == 'BUILD_FAILED')
                if field == 'reused_ticket':
                    claim = next(e for e in state['events'] if e['action'] == 'CLAIM')
                    claim['ticket'] = failure['ticket'] = value
                else:
                    failure[field] = value
                record.write_text(json.dumps(state))
                with self.assertRaises(ValueError):
                    audit(project, self.root)
