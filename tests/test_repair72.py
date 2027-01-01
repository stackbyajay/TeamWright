"""Self-contained controls for feedback, whole-program gating and tool persistence."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import catalog72 as catalog, editor72, repair72 as r
from aura.engineering import digest
from aura.queue import Queue
from tools import trial72 as trial

BURST='address // width == (address + length - 1) // width'
OLD=r.SEEDS['burst']
def teaching():
    return dict(old_sha256=r.lang.fingerprint(OLD),failures=[
        [0,13,13,False,True],[12,1,13,False,True],[33,6,13,False,True],
        [53,12,13,False,True],[89,2,13,False,True],[119,11,13,False,True]],
        preserve=[[0,14,13,False,False],[14,5,13,True,True],[116,2,13,False,False]])


def proof():
    def part(n,gain):
        return dict(total=n,gained=gain,retained=n-gain,lost=0,still_failed=0,errors=0,passed=n)
    return dict(**part(196608,4096),status='PASS',heldout=part(190464,3984),
                source_sha256=r.lang.fingerprint(BURST),old_sha256=r.lang.fingerprint(OLD))


def bank(src=BURST,domain='burst'):
    return dict(schema=catalog.SCHEMA,entries={'worker':catalog.entry(domain,src,proof(),'test')})


class Feedback(unittest.TestCase):
    def test_three_shared_failures(self):
        failure=r.lesson('burst_failures',teaching())['rows']
        balanced=r.lesson('burst_balanced',teaching())['rows']
        self.assertEqual(failure[:3],balanced[:3])
        self.assertEqual([sum(x[-1]==x[-2] for x in rows) for rows in [failure,balanced]],[0,3])

    def test_equal_generation_limits(self):
        a,b=[json.loads(r.payload('burst_'+arm,teaching())) for arm in ['failures','balanced']]
        self.assertEqual(a['options'],b['options'])
        self.assertEqual(a['options']['num_predict'],512)
        self.assertEqual(a['messages'][0],b['messages'][0])
        self.assertNotIn(BURST,a['messages'][1]['content'])
        self.assertNotIn(BURST,b['messages'][1]['content'])

    def test_inverted_pair_order(self):
        self.assertEqual(len(set(r.ORDER)),8)
        self.assertEqual([s.split('_')[1] for s in r.ORDER[::2]],
                         ['failures','balanced','failures','balanced'])

    def test_private_row_rejected(self):
        data=teaching()
        data['failures'][0]=[0,8,8,False,True]
        with self.assertRaises(ValueError):
            r.lesson('burst_failures',data)

    def test_duplicate_rejected(self):
        x=teaching()
        x['failures'][1]=x['failures'][0]
        with self.assertRaises(ValueError):
            r.lesson('burst_balanced',x)

    def test_wrong_old_label_or_type(self):
        for value in [True,0,None]:
            x=teaching()
            x['failures'][0][-2]=value
            with self.subTest(value=value),self.assertRaises(ValueError):
                r.lesson('burst_balanced',x)

    def test_cannot_relax_examples(self):
        x=teaching()
        x['preserve'].pop()
        with self.assertRaises(ValueError):
            r.lesson('burst_balanced',x)

    def test_parent_link(self):
        with self.assertRaises(ValueError):
            r.lesson('burst_balanced',dict(teaching(),old_sha256='unrelated'))

    def test_unknown_role(self):
        with self.assertRaises(ValueError):
            r.lesson('burst_retry',teaching())

    def test_mismatched_demo_expected(self):
        x=teaching()
        x['preserve'][1][-1]=False
        with self.assertRaises(ValueError):
            r.lesson('burst_balanced',x)

    def test_budget(self):
        self.assertEqual(trial.plan()['max_calls'],8)
        self.assertEqual(trial.plan()['attempt_limit'],1)
        self.assertEqual(trial.plan()['profile']['timeout'],300)


class Regression(unittest.TestCase):
    def decide(self,grade):
        return r.decision('burst',OLD,BURST,grade)

    def test_exact_pass(self):
        self.assertEqual(self.decide(proof()),'PASS')

    def test_gain_cannot_cancel_loss(self):
        x=proof()
        for part in [x,x['heldout']]:
            part['lost']+=1
            part['retained']-=1
            part['passed']-=1
        x['status']='FAIL'
        self.assertEqual(x['passed'],196607)
        self.assertEqual(self.decide(x),'REGRESSION')

    def test_no_regression_but_partial(self):
        x=proof()
        x.update(status='FAIL',still_failed=1,passed=x['passed']-1,gained=x['gained']-1)
        self.assertEqual(self.decide(x),'INCOMPLETE')

    def test_one_error(self):
        x=proof()
        x.update(status='FAIL',errors=1,still_failed=1,passed=x['passed']-1,gained=x['gained']-1)
        self.assertEqual(self.decide(x),'INVALID_RESULT')

    def test_reject_wrong_identity(self):
        for k in ['old_sha256','source_sha256','status']:
            with self.subTest(k=k), self.assertRaises(ValueError):
                self.decide(dict(proof(),**{k:'incorrect'}))

    def test_reject_forged_counts(self):
        for k in ['total','retained','gained','lost','passed','still_failed','errors']:
            for wrong in [-1,False,7]:
                with self.subTest(k=k,wrong=wrong),self.assertRaises(ValueError):
                    self.decide(dict(proof(),**{k:wrong}))

    def test_heldout_partition_required(self):
        x=proof()
        x['heldout']['total']-=1
        with self.assertRaises(ValueError):
            self.decide(x)

    def test_heldout_counts_cannot_exceed_all(self):
        x=proof()
        x['heldout'].update(gained=6000,retained=190464-6000)
        with self.assertRaises(ValueError):
            self.decide(x)

    def test_only_plain_expression(self):
        for expr in ['address**2','float(address)','width.real','1 / 2','width == 3','2.0','width # x',
                     'y','width == 1\n','address or "x"','True\t','address[0]']:
            with self.subTest(expr=expr),self.assertRaises((ValueError,SyntaxError)):
                r.tree('burst',expr)

    def test_two_allowed(self):
        self.assertTrue(r.observe('roundeven','reading % 2 == 0',[7,2,4]))

    def test_no_reservation_after_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            queue=Queue(Path(tmp)/'run.db')
            queue.create(r.manifest('burst',teaching()),cap=1,attempt_limit=1)
            task=queue.claim('burst','builder')
            queue.fail_build('burst','builder',task['ticket'],'INVALID_PROPOSAL')
            self.assertEqual(queue.snapshot()['state'],'BLOCKED')
            with self.assertRaises(ValueError):
                queue.claim('burst','builder')

    def test_no_network_on_receipt_replay(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(trial,'send') as send:
            with self.assertRaises(FileNotFoundError):
                trial.ask(Path(tmp),'burst_balanced',r.payload('burst_balanced',teaching()),{},'ticket')
            send.assert_not_called()


class Reuse(unittest.TestCase):
    def test_success(self):
        index=bank()
        self.assertTrue(catalog.lookup(index,digest(index),'burst',[31,1,8])['result'])
        self.assertFalse(catalog.lookup(index,digest(index),'burst',[31,2,8])['result'])

    def test_catalog_changed(self):
        index=bank()
        pin=digest(index)
        index['entries']['worker']['proof']='different'
        with self.assertRaises(ValueError):
            catalog.lookup(index,pin,'burst',[31,1,8])

    def test_signature_changed(self):
        index=bank()
        index['entries']['worker']['parameters']=['address']
        with self.assertRaises(ValueError):
            catalog.lookup(index,digest(index),'burst',[31,1,8])

    def test_conflict_holds(self):
        index=bank()
        index['entries']['second']=bank('False')['entries']['worker']
        self.assertEqual(catalog.lookup(index,digest(index),'burst',[31,1,8])['reason'],'CONFLICT')

    def test_unknown_holds(self):
        index=bank()
        self.assertEqual(catalog.lookup(index,digest(index),'unknown',[])['reason'],'MISSING_TOOL')

    def test_runtime_invariant(self):
        index=bank('True','coverage')
        self.assertEqual(catalog.lookup(index,digest(index),'coverage',[7,2,1])['reason'],'UNVERIFIED_COUNT')

    def test_zero_division_held(self):
        index=bank('count == capacity // amount','coverage')
        self.assertEqual(catalog.lookup(index,digest(index),'coverage',[0,2,0])['reason'],'INVALID_OUTPUT')

    def test_non_boolean_held(self):
        index=bank('1')
        self.assertEqual(catalog.lookup(index,digest(index),'burst',[1,2,3])['reason'],'INVALID_OUTPUT')

    def test_no_outside_contract(self):
        index=bank()
        for args in [[0,0,1],[128,1,1],[True,1,1],[2,1,33],[0,1]]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                catalog.lookup(index,digest(index),'burst',args)

    def test_roundtrip(self):
        index=bank()
        copy=json.loads(json.dumps(index))
        self.assertEqual(catalog.lookup(copy,digest(index),'burst',[10,1,12])['result'],True)


class LocalEdit(unittest.TestCase):
    def test_unchanged_excluded(self):
        options=list(editor72.proposals('burst',OLD))
        self.assertNotIn(OLD,options)
        self.assertEqual(len(set(options)),len(options))

    def test_no_feedback_no_selection(self):
        with self.assertRaises(ValueError):
            editor72.search('burst',OLD,[])

    def test_reproducible_selection(self):
        rows=teaching()['failures']+teaching()['preserve']
        a=editor72.search('burst',OLD,rows)
        self.assertEqual(a,editor72.search('burst',OLD,rows))
        self.assertEqual(r.measure('burst',a['selected'],rows)['passed'],9)

    def test_contradictions_abstain(self):
        rows=teaching()['failures']+teaching()['preserve']
        rows[-1]=rows[0][:-1]+[False]
        self.assertIsNone(editor72.search('burst',OLD,rows)['selected'])
