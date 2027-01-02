"""Matched local queue arm of the pinned Noodle comparison.

The Go arm lives in tools/noodle841/probes_test.go and runs only against
the separately verified Noodle source. This suite does not invoke Go.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from aura.engineering import digest, run_suite
from aura.queue import Queue

START = 'def value(x): return 0\n'
LEFT = 'def value(x): return x+1\n'
RIGHT = 'def value(x): return x*2\n'


def _checks(module, n, result):
    return {f'test_{module}.py': f'''import unittest, {module}
class Case(unittest.TestCase):
    def test_value(self):
        self.assertEqual({module}.value({n}), {result})
'''}


def plan(overlap=False):
    jobs = {}
    for name, model in [('a', lambda x: x+1), ('b', lambda x: x*2)]:
        file = 'a' if overlap else name
        jobs[name] = dict(files={file+'.py': START}, brief='Repair value',
                          instructions='Change only '+file+'.py',
                          public=_checks(file, 3, model(3)), private=_checks(file, 7, model(7)),
                          needs=[])
    return dict(goal='Repair two functions', jobs=jobs, final={'test_both.py': '''import unittest, a, b
class Case(unittest.TestCase):
    def test_both(self):
        self.assertEqual((a.value(5), b.value(5)), (6,10))
'''})


class Noodle841(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.db = self.home / 'queue.db'

    def test_capacity_and_cancel(self):
        q = Queue(self.db)
        q.create(plan(), cap=1)
        first = q.claim('a', 'left')['ticket']
        with self.assertRaisesRegex(ValueError, 'cap'):
            q.claim('b', 'right')
        q.cancel()
        with self.assertRaises(ValueError):
            q.submit('a', dict(ticket=first, files={'a.py': LEFT}))
        s = q.snapshot()
        self.assertEqual(s['state'], 'CANCELLED')
        self.assertEqual([e['task'] for e in s['events'] if e['action']=='CLAIM'], ['a'])
        self.assertNotIn('integration', s)
        self.assertEqual(s['plan']['jobs']['a']['files'], {'a.py': START})
        self.assertEqual(s['plan']['jobs']['b']['files'], {'b.py': START})

    def test_review_holds_capacity(self):
        q = Queue(self.db)
        q.create(plan(), cap=1)
        ticket = q.claim('a', 'left')['ticket']
        candidate = q.submit('a', dict(ticket=ticket, files={'a.py': LEFT}))
        with self.assertRaisesRegex(ValueError, 'cap'):
            q.claim('b', 'right')
        self.assertEqual(q.check('a', 'qa', candidate)['status'], 'PASS')
        self.assertTrue(q.claim('b', 'right')['ticket'])

    def test_reopen_reviews_and_join_once(self):
        q = Queue(self.db)
        q.create(plan(), cap=2)
        submitted = {}
        for name, code, owner in [('a', LEFT, 'left'), ('b', RIGHT, 'right')]:
            ticket = q.claim(name, owner)['ticket']
            submitted[name] = q.submit(name, dict(ticket=ticket, files={name+'.py': code}))
        state = q.snapshot()
        self.assertEqual([state['tasks'][k]['state'] for k in ('a','b')], ['SUBMITTED','SUBMITTED'])
        # Only the reopened queue is used from here. Review ownership survives.
        q = Queue(self.db)
        for name in ('a','b'):
            with self.assertRaises(ValueError):
                q.claim(name, 'replace')
            self.assertEqual(q.check(name, 'qa', submitted[name])['status'], 'PASS')
        merged = q.join('qa')
        self.assertEqual(merged['status'], 'PASS')
        self.assertEqual(merged['candidate'], digest({'a.py': LEFT, 'b.py': RIGHT}))
        self.assertEqual(run_suite({'a.py': LEFT,'b.py': RIGHT}, plan()['final'])['status'], 'PASS')
        before = q.snapshot()
        with self.assertRaises(ValueError):
            q.join('qa')
        self.assertEqual(q.snapshot(), before)
        self.assertEqual([e['task'] for e in before['events'] if e['action']=='CLAIM'], ['a','b'])
        self.assertEqual(sum(e['action']=='JOINED' for e in before['events']), 1)

    def test_overlap_refused_before_dispatch(self):
        queue = Queue(self.db)
        with self.assertRaises(ValueError):
            queue.create(plan(overlap=True), cap=2)
        self.assertFalse(self.db.exists())
        # A disjoint plan and candidate only in its own scope are accepted.
        queue.create(plan(), cap=2)
        ticket = queue.claim('a', 'left')['ticket']
        with self.assertRaises(ValueError):
            queue.submit('a', dict(ticket=ticket, files={'a.py': LEFT, 'b.py': RIGHT}))
        self.assertEqual(queue.snapshot()['tasks']['b']['attempt'], 0)
        self.assertTrue(queue.submit('a', dict(ticket=ticket, files={'a.py': LEFT})))

    def test_predecessor_review_before_dependent_dispatch(self):
        design = plan()
        design['jobs']['b']['needs'] = ['a']
        q = Queue(self.db)
        q.create(design, cap=2)
        ticket = q.claim('a', 'left')['ticket']
        candidate = q.submit('a', dict(ticket=ticket, files={'a.py': LEFT}))
        with self.assertRaisesRegex(ValueError, 'unavailable'):
            q.claim('b', 'right')
        self.assertEqual(q.check('a', 'qa', candidate)['status'], 'PASS')
        self.assertTrue(q.claim('b', 'right')['ticket'])
