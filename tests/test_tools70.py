"""No inference, no saved results, and no private test fixtures required."""
import json
from pathlib import Path
import tempfile
import unittest

from aura import tools70 as t
from aura.engineering import digest
from aura.queue import Queue
from tools import trial70 as trial

GOOD = '(count - 1) * capacity < amount <= count * capacity'


def fake_report(src, p=None):
    size=6822 if p else 110939
    r=dict(status='PASS', source_sha256=t.fingerprint(src), total=size, passed=size,
           frozen_sha256=t.FROZEN)
    if p:
        r.update(function=p['function'], parameters=p['params'])
    return r


def registered():
    return dict(schema=t.SCHEMA,source=GOOD,verification=digest(fake_report(GOOD)))


class Rules(unittest.TestCase):
    def setUp(self):
        self.p=trial.plan()['projects']
        self.network=self.p['network']
        self.selection=t.discover(t.SCHEMA,[registered()],fake_report)
        self.handoff=t.diagnose(self.network,self.selection)

    def test_missing_capability(self):
        self.assertEqual(t.discover(t.SCHEMA,[],None),dict(action='CREATE'))

    def test_unfamiliar_schema(self):
        self.assertEqual(t.discover('other',[registered()],None),dict(action='HOLD'))

    def test_retain_pcm_dispatch(self):
        rec=dict(width=4,hits=[0,-1,1],actual=[0,-1,9])
        self.assertEqual(t.discover('pcm.position.v1',[],None,trace=rec)['status'],'NO_FAILURE')

    def test_ambiguous(self):
        self.assertEqual(t.discover(t.SCHEMA,[registered()]*2,None),dict(action='HOLD'))

    def test_mixed_catalog(self):
        self.assertEqual(t.discover(t.SCHEMA,[dict(schema='other'),registered()],fake_report),
                         self.selection)

    def test_verifier_reruns(self):
        seen=[]
        def recheck(source):
            seen.append(source)
            return dict(fake_report(source),status='FAIL')
        with self.assertRaises(ValueError):
            t.discover(t.SCHEMA,[registered()],recheck)
        self.assertEqual(seen,[GOOD])

    def test_wrong_frozen_fixture_or_hash(self):
        for k in ['status','source_sha256','frozen_sha256','passed','total']:
            with self.subTest(field=k), self.assertRaises(ValueError):
                t.verify_gate(dict(fake_report(GOOD),**{k:None}),GOOD)

    def test_laundered_entry(self):
        with self.assertRaises(ValueError):
            t.discover(t.SCHEMA,[dict(registered(),source='False')],fake_report)

    def test_diagnosis_rule_binding(self):
        for field in ('source','verification','rule_id'):
            changed=dict(self.selection)
            changed[field]+=' '
            with self.subTest(field=field),self.assertRaises(ValueError):
                t.direct(self.network,changed,self.handoff)

    def test_boolean_integer_collision(self):
        self.handoff['rows'][0][-1]=1
        with self.assertRaises(ValueError):
            t.direct(self.network,self.selection,self.handoff)

    def test_wrong_project(self):
        with self.assertRaises(ValueError):
            t.direct(self.p['printing'],self.selection,self.handoff)

    def test_against_uniform_labels(self):
        for pairs in [[[0,7],[14,7]],[[1,7],[2,7]],[]]:
            with self.subTest(pairs=pairs),self.assertRaises(ValueError):
                t.diagnose(dict(self.network,public=pairs),self.selection)

    def test_disagreement_arrests_release(self):
        rule='count == 0'
        entry=dict(schema=t.SCHEMA,source=rule,verification=digest(fake_report(rule)))
        with self.assertRaisesRegex(ValueError,'contradictory'):
            t.diagnose(self.network,t.discover(t.SCHEMA,[entry],fake_report))

    def test_narrow_grammar(self):
        for expr in ['amount.real','abs(amount)','count # ignore','42','amount ** 1','0.1',
                     'amount / capacity','a','amount[0]','0'*513,'True or str(count)','"x"']:
            with self.subTest(expr=expr),self.assertRaises((SyntaxError,ValueError)):
                t.expression(expr,t.ARGS)

    def test_strict_predicate(self):
        with self.assertRaises(ValueError):
            t.check(t.expression('1',t.ARGS),1,1,1)

    def test_range(self):
        for args in [(True,1,1),(-1,1,0),(0,0,0),(0,1,False),(2**53,1,0),
                     (1,2**31,0),(1,1,2**53+1)]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                t.check(t.expression(GOOD,t.ARGS),*args)
        self.assertFalse(t.check(t.expression(GOOD,t.ARGS),t.LIMIT,1,t.LIMIT+1))

    def test_both_shift_directions(self):
        for p in self.p.values():
            repair=t.direct(p,self.selection,t.diagnose(p,self.selection))
            node=t.body(p,repair)
            for n,w in [(0,1),(1,3),(3,3),(4,3),(t.LIMIT,1),(t.LIMIT,2**31-1)]:
                actual=t.compute(node,dict(zip(p['params'],[n,w])))
                self.assertIs(type(actual),int)
                self.assertTrue((actual-1)*w < n <= actual*w)

    def test_mixed_errors(self):
        a=dict(self.network,source=t.render(self.network,'byte_count // mtu + (1 if byte_count == 0 else 0)'))
        with self.assertRaisesRegex(ValueError,'unit correction'):
            t.direct(a,self.selection,t.diagnose(a,self.selection))

    def test_reject_rewrite_scope_change(self):
        for code in ['@dec\ndef packet_count(byte_count, mtu): return 1',
                     'def other(byte_count, mtu): return 1','def packet_count(x,y): return x',
                     'def packet_count(byte_count, mtu=1): return 0',self.network['source']+'x=1',
                     'def packet_count(byte_count, mtu): return byte_count.bit_length()']:
            with self.subTest(code=code),self.assertRaises(ValueError):
                t.body(self.network,code)

    def test_rename_rechecks_donor(self):
        source=t.render(self.network,'(byte_count + mtu - 1) // mtu')
        verify=lambda s:fake_report(s,self.network)
        self.assertEqual(t.transfer(self.network,self.p['printing'],source,verify),
                         t.render(self.p['printing'],'(records + page_size - 1) // page_size'))
        with self.assertRaises(ValueError):
            t.transfer(self.network,self.p['printing'],source,lambda s:fake_report(s,self.p['printing']))

    def test_incompatible_donor(self):
        with self.assertRaisesRegex(ValueError,'incompatible'):
            t.transfer(self.network,self.p['warehouse'],'',None)


class Trial(unittest.TestCase):
    def setUp(self):
        self.manifest=trial.manifest(trial.plan())

    def test_dependencies(self):
        with tempfile.TemporaryDirectory() as d:
            q=Queue(Path(d)/'run.db')
            q.create(self.manifest,cap=1,attempt_limit=1)
            for task in trial.ORDER[1:]:
                with self.assertRaises(ValueError):
                    q.claim(task,'builder')
            self.assertEqual(q.snapshot()['tasks']['tool']['attempt'],0)

    def test_equal_information(self):
        for project in ('network','warehouse'):
            outputs=[]
            for kind in ('target','rewrite'):
                name=project+'_'+kind
                packet=self.manifest['jobs'][name]
                body=json.loads(trial.payload(name,packet,dict(rows=[[1,5,0,False]],rule=GOOD)))
                self.assertEqual(body['options']['num_predict'],512)
                prompt=body['messages'][1]['content']
                self.assertNotIn(GOOD,prompt)
                self.assertNotIn('test_extra_',prompt)
                outputs.append(prompt.split('False]]')[0])
            self.assertEqual(*outputs)

    def test_distinct_queue_owners(self):
        paths=[next(iter(job['files'])) for job in self.manifest['jobs'].values()]
        self.assertEqual(len(paths),len(set(paths)))

    def test_malformed_answer(self):
        for text in ['{}','{"expression":1}','{"expression":"0","extra":1}',
                     '{"expression":"True","expression":"False"}']:
            with self.subTest(text=text),self.assertRaises(ValueError):
                trial.decode('tool',dict(done=True,done_reason='stop',
                                        message=dict(role='assistant',content=text)))

    def test_order(self):
        self.assertEqual(trial.CALLS,['tool','network_target','network_rewrite',
                                      'warehouse_rewrite','warehouse_target'])


class Minimum(unittest.TestCase):
    def recover(self,src):
        from aura.minimality70 import recover
        return recover(t.SCHEMA,src)

    def test_rejected_rule_is_not_reused(self):
        rejected='amount <= capacity * count or (amount > capacity * count and amount - capacity * count < capacity)'
        self.assertTrue(t.check(t.expression(rejected,t.ARGS),1,2,0))
        derived=self.recover(rejected)
        self.assertEqual(derived['model_calls'],0)
        self.assertEqual(derived['source_sha256'],t.fingerprint(rejected))
        self.assertFalse(t.check(t.expression(derived['result'],t.ARGS),1,2,0))

    def test_no_coverage_term_no_repair(self):
        for text in ['amount < capacity * count','count == 1','True','amount <= capacity * amount',
                     'amount <= capacity * count + 1','not (amount <= count * capacity)']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                self.recover(text)

    def test_reject_ambiguous(self):
        with self.assertRaises(ValueError):
            self.recover('amount <= count * capacity and capacity * count >= amount')

    def test_wrong_contract(self):
        from aura.minimality70 import recover
        with self.assertRaises(ValueError):
            recover('pcm.position.v1','amount <= count * capacity')

    def test_symmetric_forms_and_boundaries(self):
        for text in ['amount <= count * capacity','capacity * count >= amount','count * capacity >= amount or False']:
            node=t.expression(self.recover(text)['result'],t.ARGS)
            for n,w in [(0,1),(1,2),(14,7),(15,7),(t.LIMIT,1),(t.LIMIT,2**31-1)]:
                m=(n+w-1)//w
                self.assertTrue(t.check(node,n,w,m))
                self.assertFalse(t.check(node,n,w,m+1))
                if m:
                    self.assertFalse(t.check(node,n,w,m-1))

    def test_private_example_cannot_override_recovered_rule(self):
        a=self.recover('amount <= count * capacity or amount == 0')
        b=self.recover('amount <= count * capacity or count == 1')
        self.assertEqual(a['result'],b['result'])
        self.assertNotEqual(a['source_sha256'],b['source_sha256'])

    def test_recovery_reservations(self):
        from tools.recovery70 import contract
        scope=contract()
        self.assertEqual(scope['roles'],trial.CALLS[1:])
        self.assertEqual(scope['max_new_requests'],4)
        self.assertEqual(scope['max_combined_requests'],5)
        self.assertEqual(scope['tool_model_requests'],0)
