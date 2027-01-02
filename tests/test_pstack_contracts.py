"""Adapt pstack's recorded TwoPhase and TwoPhaseFixed consistency cases.

https://github.com/cursor/plugins/blob/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack/skills/statechart/scripts/test/corpus/TwoPhase/report.md
https://github.com/cursor/plugins/blob/3f7f415a493a0d5d42c8a178469f0146e8e7f6a1/pstack/skills/statechart/scripts/test/corpus/TwoPhaseFixed/report.md

Here a verified component is prepared, an exhausted component has aborted,
and the joint decision is whether the application can enter owner review.
These local SQLite scenarios exercise the invariant without a model checker.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aura.queue import Queue
from tests.test_queue import mission


class TwoPhaseConsistency(TestCase):
    def submit_pair(self, second):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        db = Path(folder.name) / 'run.db'
        queue = Queue(db)
        plan = mission(two=True)
        plan['final'] = {'test_pair.py': '''import unittest
import total, extra

class Pair(unittest.TestCase):
    def test_composition(self):
        self.assertEqual(extra.double(total.double(5)), 20)
'''}
        queue.create(plan, attempt_limit=1)
        handles = {}
        for task, source in [('a', 'def double(x): return 2*x'), ('b', second)]:
            ticket = queue.claim(task, 'builder-' + task)['ticket']
            filename, = plan['jobs'][task]['files']
            handles[task] = queue.submit(task, dict(ticket=ticket, files={filename: source}))
        return db, handles

    def test_one_private_failure_blocks_join_in_either_order_after_reopen(self):
        for order in [('b', 'a'), ('a', 'b')]:
            with self.subTest(order=order):
                db, handles = self.submit_pair('def double(x): return 6')
                for task in order:
                    result = Queue(db).check(task, 'qa', handles[task])
                    self.assertEqual(result['public']['status'], 'PASS')
                    self.assertEqual(result['private']['status'], 'PASS' if task == 'a' else 'FAIL')
                    with self.assertRaisesRegex(ValueError, 'all tasks must be verified'):
                        Queue(db).join('integrator')
                state = Queue(db).snapshot()
                self.assertEqual(state['tasks']['a']['state'], 'VERIFIED')
                self.assertEqual(state['tasks']['b']['state'], 'BLOCKED')
                self.assertEqual((state['state'], state['joins']), ('BLOCKED', 0))
                self.assertNotIn('integration', state)

    def test_both_verified_allow_one_joint_decision_after_reopen(self):
        db, handles = self.submit_pair('def double(x): return x+x')
        self.assertEqual(Queue(db).check('b', 'qa', handles['b'])['status'], 'PASS')
        with self.assertRaisesRegex(ValueError, 'all tasks must be verified'):
            Queue(db).join('integrator')
        self.assertEqual(Queue(db).check('a', 'qa', handles['a'])['status'], 'PASS')
        result = Queue(db).join('integrator')
        self.assertEqual(result['suites']['integrated']['status'], 'PASS')
        with self.assertRaisesRegex(ValueError, 'all tasks must be verified'):
            Queue(db).join('integrator')
        state = Queue(db).snapshot()
        self.assertEqual((state['state'], state['joins']), ('READY_FOR_REVIEW', 1))
        self.assertEqual(state['integration'], result)
