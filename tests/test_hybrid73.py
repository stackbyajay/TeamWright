import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock,patch

from aura import hybrid73 as h, catalog73 as catalog, catalog72
from aura.engineering import digest
from tools import trial73 as t
from tools.trace66 import reply_status

D='overlap'
S='a0 < b1 and b0 < a1'
ROWS=[row+[True,False] for row in h.INPUTS[D][:2]]+[row+[v,v] for row,v in
              zip(h.INPUTS[D][2:6],[True,False,True,True])]
PROBE=h.INPUTS[D][-1]+[True,False]
GOOD={'cause':'B','expected':False}
DIAG=dict(verified=True,answer=GOOD,transport='OK')


def report(source=S,lost=0,missing=0):
    def counts(total,gains):
        return dict(total=total,gained=gains-missing,lost=lost,retained=total-gains-lost,
                    still_failed=missing,passed=total-lost-missing,errors=0)
    return dict(**counts(44100,2660),heldout=counts(44093,2657),status='FAIL' if lost+missing else 'PASS',
                source_sha256=h.tools70.fingerprint(source),old_sha256=h.tools70.fingerprint(h.SEEDS[D]))


class HandOff(unittest.TestCase):
    def test_cause_and_prediction(self):
        self.assertTrue(h.verified(D,GOOD,PROBE))
        for invalid in [None,{},dict(GOOD,cause='C'),dict(GOOD,expected=True),dict(GOOD,expected=0),dict(GOOD,extra=3)]:
            self.assertFalse(h.verified(D,invalid,PROBE))

    def test_examples(self):
        h.confirm(D,ROWS,PROBE)
        self.assertEqual(sum(n for n,_ in h.TOTALS.values()),479647)
        self.assertEqual(sum(n for _,n in h.TOTALS.values()),479619)

    def test_changed_inputs(self):
        with self.assertRaises(ValueError):
            h.confirm(D,ROWS[::-1],PROBE)

    def test_wrong_measurement(self):
        with self.assertRaises(ValueError):
            h.confirm(D,ROWS,PROBE[:-2]+[False,True])

    def test_diagnosis_is_separate(self):
        with self.assertRaises(ValueError):
            h.request(D,'diagnosis',ROWS,answer=GOOD)

    def test_ai_cannot_request_menu(self):
        with self.assertRaises(ValueError):
            h.request(D,'ai',ROWS,answer=GOOD,pool={})

    def test_diagnosis_must_match(self):
        with self.assertRaises(ValueError):
            h.request(D,'hybrid',ROWS,answer=dict(GOOD,cause='A'))

    def test_budget(self):
        s=t.plan()
        self.assertEqual(s['max_calls'],12)
        self.assertEqual((s['common']['submissions'],s['attempt_limit']),(1,1))
        self.assertTrue(all(sorted(a)==['ai','det','hybrid'] for a in s['order'].values()))
        self.assertEqual(h.CONFIG['timeout'],300)
        for k in ('ai','diagnosis'):
            req=json.loads(h.request(D,k,ROWS,answer=GOOD if k=='ai' else None))
            self.assertEqual(req['options'],dict(temperature=0,num_predict=512))
            self.assertEqual(req['model'],'qwen2.5-coder:7b')

    def test_budget_ceiling(self):
        base=dict(model=h.CONFIG['model'],done=True,done_reason='stop',message={},eval_count=512,prompt_eval_count=3584)
        self.assertEqual(reply_status(base),'OK')
        self.assertEqual(reply_status(dict(base,eval_count=513)),'OVER_LIMIT')
        self.assertEqual(reply_status(dict(base,prompt_eval_count=3585)),'OVER_LIMIT')
        self.assertEqual(reply_status(dict(base,done_reason='length')),'LIMIT_REACHED')

    def test_cancel_without_repair(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'queues').mkdir()
            transport=Mock(side_effect=AssertionError)
            for arm in ['ai','hybrid']:
                job,rec,item=t.propose(home,D,arm,(ROWS,PROBE),dict(DIAG,verified=False),{'choices':{}},transport)
                self.assertIsNone(item)
                self.assertEqual(rec['reason'],'UNVERIFIED_DIAGNOSIS')
                self.assertEqual(job.snapshot()['state'],'CANCELLED')
            transport.assert_not_called()

    def test_exhausted_no_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'queues').mkdir()
            transport=Mock(return_value=(None,'LIMIT_REACHED'))
            job,rec,item=t.propose(home,D,'ai',(ROWS,PROBE),DIAG,None,transport)
            self.assertIsNone(item)
            self.assertEqual(job.snapshot()['state'],'BLOCKED')
            self.assertEqual(rec['reason'],'LIMIT_REACHED')
            transport.assert_called_once()

    def test_wrong_approval(self):
        with self.assertRaises(ValueError):
            t.collect(Path('.'),approval='old')

    def test_changed_oracle(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp)/'ADMISSION.sha256').write_text('wrong')
            with self.assertRaises(ValueError):
                t.oracle(Path(tmp),D)


class Editing(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.menu=h.generate(D,ROWS)

    def test_limited_search(self):
        self.assertLessEqual(self.menu['examined'],2048)
        self.assertEqual(len(self.menu['choices']),5)
        self.assertEqual(self.menu['examples'],digest(ROWS))
        self.assertEqual(len({c['source'] for c in self.menu['choices'].values()}),5)

    def test_rank(self):
        items=self.menu['choices']
        key=min(items,key=lambda k:(-items[k]['passed'],items[k]['lost'],items[k]['depth'],
                                    items[k]['nodes'],len(items[k]['source']),items[k]['source']))
        self.assertEqual(self.menu['deterministic'],key)

    def test_search_limit(self):
        with patch.object(h,'LIMIT',5):
            self.assertEqual(h.generate(D,ROWS)['examined'],5)

    def test_deterministic_ignores_model(self):
        source,key=h.selected(D,'det',None,self.menu)
        self.assertEqual(self.menu['choices'][key]['source'],source)
        with self.assertRaises(ValueError):
            h.selected(D,'det',{'choice':'A'},self.menu)

    def test_hybrid_must_choose_existing_source(self):
        for key,item in self.menu['choices'].items():
            self.assertEqual(h.selected(D,'hybrid',{'choice':key},self.menu),(item['source'],key))
        for wrong in [{},{'choice':'Z'},{'choice':1},{'choice':'A','expression':S}]:
            with self.assertRaises(ValueError):
                h.selected(D,'hybrid',wrong,self.menu)

    def test_selection_shows_no_rank(self):
        payload=json.loads(h.request(D,'hybrid',ROWS,answer=GOOD,pool=self.menu))
        text=payload['messages'][-1]['content']
        for x in self.menu['choices'].values():
            self.assertIn(x['source'],text)
        self.assertNotIn('deterministic',text)
        self.assertNotIn(str(PROBE[:-2]),text)

    def test_cross_domain_menu(self):
        with self.assertRaises(ValueError):
            h.selected('raster','det',None,self.menu)

    def test_ai_only(self):
        self.assertEqual(h.selected(D,'ai',dict(expression=S),None),(S,None))
        with self.assertRaises(ValueError):
            h.selected(D,'ai',dict(expression=S,choice='A'),None)

    def test_invalid_grammar(self):
        for raw in ['index == 0','sum(a0)','a1 / 1','a0 ** a1','b1 == 3','a0 == 1 # note',S+'\n','1'*513,' or '.join(['a0']*64)]:
            with self.assertRaises(ValueError):
                h.tree(D,raw)

    def test_runtime_errors(self):
        self.assertEqual(h.run_rows(D,'1 // 0 == 0',ROWS),[None]*6)
        self.assertEqual(h.run_rows(D,'1',ROWS),[None]*6)

    def test_arithmetic(self):
        self.assertEqual(h.run_rows(D,S,ROWS),[v[-1] for v in ROWS])

    def test_same_contract(self):
        self.assertEqual(h.manifest(D,ROWS,PROBE)['jobs'][D]['brief'],h.CONTRACTS[D])

    def test_integrated_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            for path in ('queues','checks','candidates','accepted'):
                (home/path).mkdir()
            staged=t.propose(home,D,'ai',(ROWS,PROBE),DIAG,None,lambda *a:({'expression':S},'OK'))
            with patch.object(t,'oracle',return_value=report(lost=1)):
                result=t.close_lane(home,None,D+'_ai',*staged)
            self.assertEqual((result['reason'],result['queue']),('REGRESSION','BLOCKED'))
            self.assertFalse(list((home/'accepted').iterdir()))


class Verification(unittest.TestCase):
    def test_one_loss_blocks(self):
        self.assertEqual(h.decision(D,S,report(lost=1)),'REGRESSION')

    def test_incomplete_blocks(self):
        self.assertEqual(h.decision(D,S,report(missing=1)),'INCOMPLETE')

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            h.decision(D,S+' ',report())

    def test_bad_report(self):
        for key,value in [('passed',1),('lost',False),('errors',1),('total',1),('status','FAIL')]:
            with self.assertRaises(ValueError):
                h.decision(D,S,dict(report(),**{key:value}))

    def test_missing_holdout(self):
        with self.assertRaises(ValueError):
            h.decision(D,S,dict(report(),heldout={}))

    def test_wrong_heldout_size(self):
        proof=report()
        proof['heldout']['total']+=1
        with self.assertRaises(ValueError):
            h.decision(D,S,proof)

    def test_regression_cannot_be_saved(self):
        with self.assertRaises(ValueError):
            catalog.entry(D,S,report(lost=1))

    def setUp(self):
        self.prior=dict(schema=catalog72.SCHEMA,entries={})
        self.index=dict(schema=catalog.SCHEMA,prior=self.prior,entries={D+'_ai':catalog.entry(D,S,report())})

    def lookup(self,index=None,domain=D,args=(1,2,2,3)):
        index=self.index if index is None else index
        return catalog.lookup(index,digest(index),digest(self.prior),domain,args)

    def test_lookup(self):
        self.assertEqual(self.lookup(),dict(action='REUSE',roles=['overlap_ai'],result=False))
        self.assertIs(self.lookup(args=[1,10,4,7])['result'],True)

    def test_missing(self):
        self.assertEqual(self.lookup(domain='raster',args=[0,0,1,0])['action'],'HOLD')
        self.assertEqual(self.lookup(domain='unknown')['action'],'HOLD')

    def test_digest(self):
        with self.assertRaises(ValueError):
            catalog.lookup(self.index,'wrong',digest(self.prior),D,[0,1,2,3])

    def test_verbatim_prior(self):
        changed=copy.deepcopy(self.index)
        changed['prior']['entries']['fake']={}
        with self.assertRaises(ValueError):
            self.lookup(index=changed)

    def test_disagreement(self):
        raw='True'
        self.index['entries'][D+'_det']=catalog.entry(D,raw,report(raw))
        self.assertEqual(self.lookup()['reason'],'CONFLICT')

    def test_interface(self):
        self.index['entries'][D+'_ai']['contract']='changed'
        with self.assertRaises(ValueError):
            self.lookup()

    def test_bad_arguments(self):
        for domain,args in [('mixer',[0,1,True]),('mixer',[0,-17,0]),('overlap',[0,0,0,1]),
                            ('sequence',[3,0,3]),('raster',[0,1,1,0]),('raster',[0,0,16,192]),(D,[1])]:
            with self.assertRaises(ValueError):
                catalog.valid(domain,args)

    def test_boundaries(self):
        for domain,args in [('mixer',[15,-16,0]),('sequence',[63,0,64]),('raster',[11,15,16,191]),
                            ('overlap',[0,20,0,20])]:
            catalog.valid(domain,args)
