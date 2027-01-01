"""Negative controls for evidence quality on independently testable repairs."""
from pathlib import Path
import unittest
from tempfile import TemporaryDirectory

from aura.audit import audit
from aura.engineering import integrate, verify
from aura.dialogue import respond
from aura.manager import export, initialise
from aura.queue import Queue
from tests.test_engineering import example, proposal


class Subtests(unittest.TestCase):
    def setUp(self):
        self.job = example()
        self.job['files']['total.py'] += '\nsupported=[0,1]'
        self.job['public'] = {'test_total.py': '''import total, unittest
class Cases(unittest.TestCase):
    def test_product(self):
        for i in total.supported:
            with self.subTest(i=i):
                self.assertEqual(total.double(i),2*i)
'''}

    def test_dropped_swapped_duplicated(self):
        for values in ([0], [0,0], [0,1,1], [0,2]):
            with self.subTest(values=values):
                change = proposal('def double(x):return 2*x\nsupported='+repr(values))
                report = verify(self.job,'round1',change,builder='worker',reviewer='review')
                self.assertEqual(report['status'],'BLOCKED')
                joined = integrate({'job':self.job},{'job':change['files']},self.job['private'])
                self.assertEqual(joined['status'],'BLOCKED')

    def test_drop_failing_input_only(self):
        p = proposal('def double(x):return x if x==1 else 2*x\nsupported=[0]')
        self.assertEqual(verify(self.job,'round1',p,builder='a',reviewer='b')['status'],'BLOCKED')

    def test_reordering_does_not_change_coverage(self):
        p = proposal('def double(x):return 2*x\nsupported=[1,0]')
        r = verify(self.job,'round1',p,builder='a',reviewer='b')
        self.assertEqual(r['status'],'PASS')
        self.assertEqual(len(r['public']['subtests']),2)


class FreshReplay(unittest.TestCase):
    def test_fixture_change_removes_original_failure(self):
        self.replay_with_switch(False)

    def test_same_counts_different_failure(self):
        self.replay_with_switch(True)

    def replay_with_switch(self, second):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            switch = root/'enabled'
            switch.touch()
            job = example()
            for part in ('base','public','private'):
                (root/part).mkdir()
            (root/'mission.json').write_text('{"goal":"double","tasks":[{"id":"a","module":"total","needs":[]}]}')
            (root/'scope.json').write_text("""{"outcome":"Double the input","acceptance":["Check both cases"],
              "constraints":["Integer input"],"questions":{},"work_minutes":{"a":[1,2]},
              "review_minutes":[1,2],"integration_minutes":[1,2]}""")
            (root/'brief_total.md').write_text('Double integer input')
            (root/'base/total.py').write_text(job['files']['total.py'])
            (root/'public/test_total.py').write_text(f"""import unittest, total
from pathlib import Path
class Cases(unittest.TestCase):
    def test_trigger(self):
        x = 3 if Path({str(switch)!r}).exists() else 0
        self.assertEqual(total.double(x), 2*x)
    def test_alternative(self):
        x = 5 if {second} and not Path({str(switch)!r}).exists() else 0
        self.assertEqual(total.double(x), 2*x)
""")
            for name in ('test_total.py','test_integrated.py'):
                (root/'private'/name).write_text(job['private']['test_total.py'])
            out = root/'run'
            queue = Queue(out/'run.db')
            initialise(out,root)
            respond(out,'yes')
            packet = queue.snapshot()['tasks']['a']
            change = dict(proposal(),ticket=packet['ticket'])
            queue.check('a','quality',queue.submit('a',change))
            queue.join('quality')
            export(out)
            self.assertEqual(audit(root,out,rerun=True)['rerun'],'PASS')
            switch.unlink()
            self.assertEqual(audit(root,out)['rerun'],'NOT_TESTED')
            with self.assertRaisesRegex(ValueError,'baseline|repair'):
                audit(root,out,rerun=True)


class MethodKinds(unittest.TestCase):
    def test_async_and_generator_methods_cannot_silently_pass(self):
        for definition in ('async def test_x(self): self.fail()', 'def test_x(self): yield self.fail()',
                           'async def test_x(self): yield self.fail()',
                           'def test_x(self): return False',
                           'async def helper(self): self.fail()\n    def test_x(self): return self.helper()'):
            with self.subTest(definition=definition):
                job = example()
                job['private']={'test_wrong.py':'import unittest\nclass Bad(unittest.TestCase):\n    '+definition}
                r=verify(job,'round1',proposal('def double(x):return 6'),builder='a',reviewer='b')
                self.assertEqual(r['status'],'ERROR')

    def test_real_async_method(self):
        job = example()
        job['private'] = {'test_async.py':'''import unittest, total
class A(unittest.IsolatedAsyncioTestCase):
    async def test_seven(self):
        self.assertEqual(total.double(7), 14)
'''}
        r=verify(job,'round1',proposal(),builder='a',reviewer='b')
        self.assertEqual(r['status'],'PASS')
