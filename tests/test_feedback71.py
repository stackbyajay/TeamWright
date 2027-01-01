"""Controls for admission, coaching, queue behavior and equal allowances. No model calls."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from aura import feedback71 as f
from aura.queue import Queue
from tools import trial71 as trial

ARC='start == stop or (point - start) % size < (stop - start) % size'
WRONG='start <= point < stop'
COUNT='count == (amount + capacity - 1) // capacity'
EXCESS='amount <= capacity * count'


def report(domain,source,ok=True):
    n=f.SIZES[domain]
    return dict(source_sha256=f.lang.fingerprint(source),status='PASS' if ok else 'FAIL',
                total=n,passed=n-int(not ok),errors=0,false_positive=0,false_negative=int(not ok))


def samples(source,rows):
    return dict(source_sha256=f.lang.fingerprint(source),rows=rows)


def packet():
    return f.coaching('cycle',WRONG,report('cycle',WRONG,False),
                      samples(WRONG,[[4,1,0,5,False,True]]))


def handoff():
    return f.release(ARC,report('cycle',ARC),lambda s:report('cycle',s))


class Diagnostic(unittest.TestCase):
    def test_positions(self):
        for p in range(8):
            with self.subTest(point=p):
                self.assertIs(f.label('cycle',ARC,(7,2,p,8)),p in (7,0,1))
                self.assertTrue(f.label('cycle',ARC,(6,6,p,8)))
                self.assertIs(f.label('cycle',ARC,(1,3,p,8)),p in (1,2))

    def test_aliases(self):
        self.assertEqual(f.canonical('clock','hour == begin or end == begin'),
                         'point == start or stop == start')

    def test_domain_bounds(self):
        for args in [(0,0,0,1),(0,0,0,33),(32,0,0,32),(0,0,-1,2),(0,True,1,2),(0,1,2)]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                f.label('cycle',ARC,args)

    def test_exact_coverage(self):
        for n,d,k in [(0,1,0),(1,2,1),(2,2,1),(3,2,2),(2**53-1,1,2**53-1)]:
            self.assertTrue(f.label('coverage',COUNT,[n,d,k]))
            self.assertFalse(f.label('coverage',COUNT,[n,d,k+1]))

    def test_coverage_bounds(self):
        for args in [(True,2,1),(0,0,1),(-1,1,0),(0,1,2**53+1),(1,2**31,1),(2**53,1,1)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                f.label('coverage',COUNT,args)

    def test_strict_bool(self):
        with self.assertRaises(ValueError):
            f.label('cycle','0',(0,0,0,32))

    def test_syntax(self):
        for text in ['point.real','int(point)','point == 2','point == 0 # anything','point\n',
                     'point == 0 and "x"','hour == 1','point / size','point ** 1','point\t== 0']:
            with self.subTest(expr=text),self.assertRaises((ValueError,SyntaxError)):
                f.canonical('cycle',text)

    def test_unmapped_name_in_clock(self):
        with self.assertRaises(ValueError):
            f.canonical('clock',ARC)

    def test_exact_check(self):
        self.assertTrue(f.guard('cycle',ARC,report('cycle',ARC)))
        self.assertFalse(f.guard('cycle',WRONG,report('cycle',WRONG,False)))

    def test_proof_arithmetic(self):
        proof=report('cycle',ARC)
        for change in [dict(total=0),dict(passed=0),dict(errors=False),dict(false_positive=-1),
                       dict(extra=0),dict(status='FAIL'),dict(source_sha256='bad')]:
            with self.subTest(change=change),self.assertRaises(ValueError):
                f.guard('cycle',ARC,dict(proof,**change))

    def test_cross_contract_proof(self):
        with self.assertRaises(ValueError):
            f.guard('coverage',ARC,report('cycle',ARC))

    def test_false_approval(self):
        with self.assertRaises(ValueError):
            f.guard('cycle',WRONG,dict(report('cycle',WRONG,False),status='PASS'))


class Correction(unittest.TestCase):
    def test_feedback_is_typed(self):
        self.assertEqual(packet()['rows'][0][-2:],[False,True])

    def test_archived_control(self):
        lesson=f.coaching('coverage',EXCESS,report('coverage',EXCESS,False),
                          samples(EXCESS,[[41,41,2,True,False]]))
        self.assertEqual(lesson['parent'],f.lang.fingerprint(EXCESS))

    def test_wrong_coaching_pool(self):
        with self.assertRaises(ValueError):
            f.coaching('coverage',EXCESS,report('coverage',EXCESS,False),
                       samples(EXCESS,[[4,4,2,True,False]]))

    def test_coaching_on_good_source(self):
        with self.assertRaises(ValueError):
            f.coaching('cycle',ARC,report('cycle',ARC),samples(ARC,[[0,1,0,5,True,False]]))

    def test_false_labels(self):
        good=[4,1,0,5,False,True]
        for rows in [[],[good]*2,[good]*7,[[4,1,0,5,0,True]],[[4,1,0,5,False,1]],
                     [[0,1,1,5,False,True]],[[4,1,0,5,True,False]],[[4,1,0,6,False,True]],
                     [[0,1,0,5,True,True]],[[0,1,0,False,True]]]:
            with self.subTest(rows=rows),self.assertRaises(ValueError):
                f.coaching('cycle',WRONG,report('cycle',WRONG,False),samples(WRONG,rows))

    def test_mismatched_feedback(self):
        with self.assertRaises(ValueError):
            f.coaching('cycle',WRONG,report('cycle',WRONG,False),samples(ARC,packet()['rows']))

    def test_equal_context(self):
        a=json.loads(f.payload('cycle_control',parent=WRONG))
        b=json.loads(f.payload('cycle_guided',parent=WRONG,evidence=packet()))
        self.assertEqual(a['options'],b['options'])
        self.assertEqual(a['options']['num_predict'],512)
        self.assertEqual(a['messages'][0],b['messages'][0])
        self.assertNotIn('counterexamples',a['messages'][1]['content'])
        self.assertIn('counterexamples',b['messages'][1]['content'])
        self.assertNotIn(ARC,b['messages'][1]['content'])

    def test_control_isolation(self):
        with self.assertRaises(ValueError):
            f.payload('cycle_control',parent=WRONG,evidence=packet())
        with self.assertRaises(ValueError):
            f.payload('cycle_create',parent=WRONG)

    def test_changed_failed_parent(self):
        with self.assertRaises(ValueError):
            f.payload('cycle_guided',parent='False',evidence=packet())


class Transfer(unittest.TestCase):
    def test_reload_before_release(self):
        seen=[]
        def verify(value):
            seen.append(value)
            return report('cycle',value)
        self.assertEqual(f.release(ARC,report('cycle',ARC),verify),handoff())
        self.assertEqual(seen,[ARC])

    def test_contradiction_on_measurements(self):
        with self.assertRaises(ValueError):
            f.release(WRONG,report('cycle',WRONG),lambda x:report('cycle',x))

    def test_changed_verdict(self):
        with self.assertRaises(ValueError):
            f.release(ARC,report('cycle',ARC),lambda s:report('cycle',s,False))

    def test_wrong_consumer(self):
        with self.assertRaises(ValueError):
            f.payload('clock_guided',evidence=dict(handoff(),consumer='unrelated'))

    def test_source_only_in_guided(self):
        hand=handoff()
        blind=json.loads(f.payload('clock_control',evidence=hand))
        guided=json.loads(f.payload('clock_guided',evidence=hand))
        self.assertNotIn(ARC,blind['messages'][1]['content'])
        self.assertIn(ARC,guided['messages'][1]['content'])
        for request in (guided,blind):
            self.assertIn(json.dumps(hand['rows']),request['messages'][1]['content'])

    def test_no_early_clock(self):
        with tempfile.TemporaryDirectory() as d:
            q=Queue(Path(d)/'run.db')
            q.create(f.jobs('main',EXCESS),cap=1,attempt_limit=2)
            with self.assertRaises(ValueError):
                q.claim('clock','builder')
            self.assertEqual(q.snapshot()['tasks']['clock']['attempt'],0)

    def test_bound_failed_budget(self):
        with tempfile.TemporaryDirectory() as d:
            q=Queue(Path(d)/'run.db')
            q.create(f.jobs('main',EXCESS),cap=1,attempt_limit=2)
            for status in ['OPEN','BLOCKED']:
                job=q.claim('cycle','builder')
                q.fail_build('cycle','builder',job['ticket'],'INVALID_PROPOSAL')
                self.assertEqual(q.snapshot()['state'],status)
            with self.assertRaises(ValueError):
                q.claim('cycle','builder')

    def test_invalid_verifier_pin(self):
        with tempfile.TemporaryDirectory() as d:
            base=Path(d)
            (base/'ADMISSION.sha256').write_text('x')
            with self.assertRaises(ValueError):
                trial.gate(base,'cycle',ARC)

    def test_unknown_assignment(self):
        with self.assertRaises(ValueError):
            f.payload('repeat')

    def test_replay_never_calls_model(self):
        with tempfile.TemporaryDirectory() as d, patch.object(trial,'send') as send:
            with self.assertRaises(FileNotFoundError):
                trial.ask(Path(d),'cycle_create',f.payload('cycle_create'),None,'ticket')
            send.assert_not_called()

    def test_bad_model_json(self):
        for content in ['{}','{"expression":1}','{"expression":"True","expression":"False"}']:
            with self.subTest(content=content),self.assertRaises(ValueError):
                trial.decode('tool',dict(done=True,done_reason='stop',
                             message=dict(role='assistant',content=content)))


class Policy(unittest.TestCase):
    """Exercise rare branches with isolated transport and admission fixtures."""

    @staticmethod
    def fake_gate(base,domain,source,*,feedback=False):
        if feedback:
            rows=[[41,41,2,True,False]] if domain=='coverage' else [[4,1,0,5,False,True]]
            return samples(source,rows)
        return report(domain,source,source in (ARC,COUNT))

    def run_trial(self,first):
        def scripted(role,body,link,ticket):
            if role=='cycle_create':
                return first
            return None,'TIMEOUT'
        with tempfile.TemporaryDirectory() as d,patch.object(trial,'gate',self.fake_gate):
            with patch('builtins.print'):
                legacy='amount <= capacity * count or (amount > capacity * count and amount - capacity * count < capacity)'
                return trial.Campaign(Path(d),Path(d),legacy,scripted).run()

    def test_timeout_holds_descendants_and_preserves_unrelated_tasks(self):
        x=self.run_trial((None,'TIMEOUT'))
        self.assertEqual(x['calls'],['cycle_create','coverage_control','coverage_guided'])
        self.assertEqual(x['queues']['main']['state'],'CANCELLED')
        self.assertEqual(x['queues']['main']['attempts'],dict(cycle=1,clock=0))
        self.assertEqual(x['queues']['coverage_control']['state'],'BLOCKED')

    def test_malformed_expression_gets_no_retry(self):
        x=self.run_trial(('point < unknown','OK'))
        self.assertEqual(x['queues']['main']['state'],'CANCELLED')
        self.assertEqual(x['unissued'],f.ORDER[3:])

    def test_failed_behavior_gets_one_pair(self):
        x=self.run_trial((WRONG,'OK'))
        self.assertEqual(x['calls'],f.ORDER[:5])
        self.assertEqual(x['queues']['main']['state'],'BLOCKED')
        self.assertEqual(x['queues']['main']['attempts'],dict(cycle=2,clock=0))

    def test_changed_record_stops_before_dispatch(self):
        with tempfile.TemporaryDirectory() as d,patch.object(trial,'gate',self.fake_gate):
            campaign=trial.Campaign(Path(d),Path(d),EXCESS,None)
            campaign.results['cycle_create']=dict(source_sha256=f.lang.fingerprint(ARC))
            with self.assertRaisesRegex(ValueError,'changed rejected parent'):
                campaign.attempt('cycle_guided',WRONG,packet())
            self.assertFalse(campaign.used)
