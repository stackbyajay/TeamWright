from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura.queue import Queue, ready, validate
from aura.engineering import digest
from tests.test_engineering import example, checks, proposal


def mission(two=False):
    jobs = {'a':example()}
    if two:
        other = example()
        other['files'] = {'extra.py':other['files']['total.py']}
        for key in ('public','private'):
            other[key] = {'test_extra.py':other[key]['test_total.py'].replace('total','extra')}
        jobs['b'] = other
    return dict(goal='Double x',jobs=jobs, final=checks(9))


class QueueTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/'project.db'
        self.at = 10000
        self.q = Queue(self.db,lambda:self.at)

    def submitted(self,good=True):
        reply = proposal() if good else proposal('def double(x):return 6')
        reply.update(ticket=self.q.claim('a','builder')['ticket'])
        return self.q.submit('a',reply)

    def test_race(self):
        self.q.create(mission())
        def attempt(n):
            try:
                self.q.claim('a',str(n))
                return 1
            except ValueError:
                return 0
        with ThreadPoolExecutor(8) as pool:
            self.assertEqual(sum(pool.map(attempt,range(16))),1)
        self.assertEqual(self.q.snapshot()['tasks']['a']['attempt'],1)

    def test_restart_and_stale(self):
        self.q.create(mission())
        first = self.q.claim('a','builder',1)
        self.at += 1
        second = Queue(self.db,lambda:self.at).claim('a','builder')
        with self.assertRaisesRegex(ValueError,'stale'):
            self.q.submit('a',dict(proposal(),ticket=first['ticket']))
        self.q.submit('a',dict(proposal(),ticket=second['ticket']))
        self.assertEqual(self.q.snapshot()['tasks']['a']['attempt'],2)

    def test_cap(self):
        self.q.create(mission(True),cap=1)
        self.q.claim('a','Alice')
        with self.assertRaisesRegex(ValueError,'cap'):
            self.q.claim('b','Bob')

    def test_cancel(self):
        self.q.create(mission())
        reply = dict(proposal(),ticket=self.q.claim('a','builder')['ticket'])
        self.q.cancel()
        with self.assertRaises(ValueError):
            self.q.submit('a',reply)
        self.assertEqual(self.q.snapshot()['state'],'CANCELLED')

    def test_attempt_budget(self):
        self.q.create(mission(),attempt_limit=2)
        for _ in range(2):
            self.q.claim('a','builder',1)
            self.at += 2
        self.assertEqual(self.q.snapshot()['tasks']['a']['state'],'BLOCKED')
        with self.assertRaises(ValueError):
            self.q.claim('a','builder')

    def test_retry_and_audit(self):
        self.q.create(mission())
        self.assertEqual(self.q.check('a','qa',self.submitted(False))['status'],'FAIL')
        cid = self.submitted()
        with self.assertRaises(ValueError):
            self.q.check('a','qa','old-id')
        self.q.check('a','qa',cid)
        s = self.q.snapshot()
        self.assertEqual([r['status'] for r in s['tasks']['a']['history']],['FAIL','PASS'])
        self.assertEqual(s['tasks']['a']['state'],'VERIFIED')

    def test_invalid_graphs(self):
        for needs in (['a'],['nonexistent'],['b','b'],'b'):
            plan = mission(True)
            plan['jobs']['a']['needs'] = needs
            with self.assertRaises(ValueError):
                validate(plan)
        plan = mission(True)
        plan['jobs']['b']['files'] = plan['jobs']['a']['files']
        with self.assertRaises(ValueError):
            validate(plan)

    def test_dependencies(self):
        plan = mission(True)
        plan['jobs']['b']['needs'] = ['a']
        self.q.create(plan)
        self.assertEqual(ready(self.q.snapshot()),['a'])
        with self.assertRaises(ValueError):
            self.q.claim('b','builder')
        self.q.check('a','qa',self.submitted())
        self.assertEqual(ready(self.q.snapshot()),['b'])

    def test_no_self_approval(self):
        self.q.create(mission())
        cid = self.submitted()
        with self.assertRaises(ValueError):
            self.q.check('a',' BUILDER ',cid)
        self.q.check('a','qa',cid)
        with self.assertRaises(ValueError):
            self.q.join('builder')
        self.assertEqual(self.q.join('qa')['status'],'PASS')
        self.assertEqual(self.q.snapshot()['state'],'READY_FOR_REVIEW')

    def test_join_failure(self):
        plan = mission()
        plan['final']={'test_i.py':checks(7)['test_total.py'].replace('14)','15)')}
        self.q.create(plan)
        self.q.check('a','qa',self.submitted())
        self.assertEqual(self.q.join('qa')['status'],'FAIL')
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')

    def test_crash_during_check(self):
        self.q.create(mission())
        cid = self.submitted()
        with patch('aura.queue.verify',side_effect=RuntimeError('simulate interrupted process')):
            with self.assertRaises(RuntimeError):
                self.q.check('a','qa',cid)
        self.at += 181
        self.assertEqual(self.q.snapshot()['tasks']['a']['state'],'SUBMITTED')
        self.assertEqual(self.q.check('a','qa',cid)['status'],'PASS')

    def test_cancel_during_join(self):
        self.q.create(mission())
        self.q.check('a','qa',self.submitted())
        def cancelled(*args):
            self.q.cancel()
            return dict(status='PASS',candidate=digest({}))
        with patch('aura.queue.integrate',side_effect=cancelled):
            with self.assertRaisesRegex(ValueError,'superseded'):
                self.q.join('qa')
        self.assertEqual(self.q.snapshot()['state'],'CANCELLED')

    def test_duplicate_creation(self):
        self.q.create(mission())
        with self.assertRaises(FileExistsError):
            self.q.create(mission())

    def test_stopped_when_only_blockers_remain(self):
        self.q.create(mission(True),attempt_limit=1)
        self.q.claim('a','X',1)
        self.at += 2
        self.assertEqual(ready(self.q.snapshot()),['b'])
        self.q.claim('b','X',1)
        self.at += 1
        with self.assertRaises(ValueError):
            self.q.claim('b','Y',1)
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')

    def test_check_expiry_budget(self):
        self.q.create(mission(), attempt_limit=1)
        cid = self.submitted()
        with patch('aura.queue.verify',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.q.check('a','qa',cid)
        self.at += 181
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')

    def test_join_expiry_budget(self):
        self.q.create(mission(), attempt_limit=1)
        self.q.check('a','qa',self.submitted())
        with patch('aura.queue.integrate',side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                self.q.join('qa')
        self.at += 901
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')

    def test_retry_identical_bytes(self):
        self.q.create(mission())
        old = self.submitted()
        with patch('aura.queue.verify',return_value={'status':'TIMEOUT'}):
            self.q.check('a','qa',old)
        reply = dict(proposal(), ticket=self.q.claim('a','new')['ticket'])
        new = self.q.submit('a',reply)
        self.assertNotEqual(old,new)
        for reviewer, ident in [('qa',old),('builder',new)]:
            with self.assertRaises(ValueError):
                self.q.check('a',reviewer,ident)
        self.q.check('a','qa',new)
        with self.assertRaises(ValueError):
            self.q.join('builder')

    def test_cross_task_collision(self):
        for name in ('test_total.py','json.py'):
            plan = mission(True)
            plan['jobs']['b']['files']={name:'pass'}
            with self.assertRaises(ValueError):
                self.q.create(plan)
            self.assertFalse(self.db.exists())

    def test_conflicting_join_inventory(self):
        self.q.create(mission())
        self.q.check('a','qa',self.submitted())
        with patch('aura.queue.integrate',return_value=dict(status='PASS',candidate='bad',suites={})):
            self.assertEqual(self.q.join('qa')['status'],'BLOCKED')
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')
