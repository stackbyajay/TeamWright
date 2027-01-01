import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch

from aura import investigation74 as h, catalog74 as c
from aura.engineering import digest
from tools import trial74 as t,alignment as a


D='grant'
ROWS=[row+[current,want] for row,(current,want) in zip(h.INPUTS[D],
        [(True,False),(True,False),(True,True),(False,False),(True,True),(True,True)])]
PROBE=[6,4,10,True,False]
GOOD={'cause':'D','expected':False}
SOURCE='used + need < depth'
EXP=h.INPUTS[D]+[[0,1,2],[0,2,2]]


def label(x):
    used,need,depth=x
    return x+[used+need<=depth,used+need<depth]


def report(source=SOURCE,lost=0,missing=0):
    def counts(total,gains):
        return dict(total=total,gained=gains-missing,lost=lost,retained=total-gains-lost,
                    still_failed=missing,passed=total-lost-missing,errors=0)
    return dict(**counts(7176,299),heldout=counts(7167,295),status='FAIL' if lost+missing else 'PASS',
                source_sha256=h.tools70.fingerprint(source),old_sha256=h.tools70.fingerprint(h.SEEDS[D]))


class Inquiry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pool=h.generate(D,ROWS)
        cls.active=h.investigate(D,'active',cls.pool,ROWS,label)
        cls.fixed=h.investigate(D,'fixed',cls.pool,ROWS,label)
        cls.panel=ROWS+[s['row'] for s in cls.active['steps']]

    def test_cardinalities(self):
        self.assertEqual({d:len(set(h.space(d))) for d in h.NAMES},h.TOTALS)
        self.assertEqual(sum(h.TOTALS.values()),35000)

    def test_baseline_probes_excluded(self):
        for panel in [self.active,self.fixed]:
            inputs=[step['input'] for step in panel['steps']]
            self.assertEqual(len(inputs),2)
            self.assertNotEqual(*inputs)
            self.assertFalse(any(x in h.INPUTS[D] for x in inputs))

    def test_fixed_independent_of_outputs(self):
        first=sorted([list(x) for x in h.space(D) if list(x) not in h.INPUTS[D]],key=lambda x:digest([D,x]))[:2]
        self.assertEqual(first,[s['input'] for s in self.fixed['steps']])

    def test_active_has_maximal_split(self):
        candidates=self.pool['choices']
        available=[list(x) for x in h.space(D) if list(x) not in h.INPUTS[D]]
        vector={k:tuple(h.outputs(D,v['source'],[x+[None,None] for x in available])) for k,v in candidates.items()}
        used=[]
        for item in self.active['steps']:
            def pairs(keys,i):
                vals=[col[i] for col in set(vector[k] for k in keys)]
                return sum(vals.count(x)*(len(vals)-vals.count(x)) for x in set(vals))//2
            best=max([pairs(item['leaders'],i),pairs(candidates,i)] for i,x in enumerate(available) if x not in used)
            self.assertEqual(item['score'],best)
            used.append(item['input'])

    def test_measurement_budget(self):
        callback=Mock(side_effect=label)
        h.investigate(D,'active',self.pool,ROWS,callback)
        self.assertEqual(callback.call_count,2)

    def test_changed_query_rejected(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'active',self.pool,ROWS,lambda x:ROWS[0])

    def test_changed_seed_reading(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'active',self.pool,ROWS,lambda x:x+[not label(x)[-2],True])

    def test_wrong_type(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'fixed',self.pool,ROWS,lambda x:x+[label(x)[-2],1])

    def test_wrong_method(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'guided',self.pool,ROWS,label)

    def test_menu_identity(self):
        for panel in [self.active,self.fixed]:
            self.assertEqual(panel['pool']['inventory'],self.pool['inventory'])
            for k,v in panel['pool']['choices'].items():
                self.assertEqual(v['source'],self.pool['choices'][k]['source'])
                self.assertLessEqual(v['passed'],8)
        self.assertLessEqual(self.pool['examined'],2048)

    def test_uniform_grid(self):
        menu=copy.deepcopy(self.pool)
        for c in menu['choices'].values():
            c['source']=SOURCE
        result=h.investigate(D,'active',menu,ROWS,label)
        for i,row in enumerate(result['steps']):
            self.assertEqual(row['score'],[0,0])
            self.assertEqual(row['input'],self.fixed['steps'][i]['input'])

    def test_prior_example_hash(self):
        with self.assertRaises(ValueError):
            h.rescore(D,self.pool,ROWS[::-1])

    def test_first_answer_preserved(self):
        initial={'cause':'A','expected':True}
        body=h.request(D,'diagnosis',self.panel,prior=initial)
        text=json.loads(body)['messages'][-1]['content']
        self.assertIn(json.dumps(initial,separators=(',',':')),text)
        self.assertNotIn('Confirmed defect',text)
        self.assertNotIn('active',text)
        self.assertNotIn('fixed',text)

    def test_no_initial_leak(self):
        with self.assertRaises(ValueError):
            h.request(D,'initial',ROWS,prior=GOOD)

    def test_no_menu_at_diagnosis(self):
        with self.assertRaises(ValueError):
            h.request(D,'diagnosis',self.panel,prior=GOOD,pool=self.active['pool'])

    def test_no_menu_for_writer(self):
        with self.assertRaises(ValueError):
            h.request(D,'ai',self.panel,answer=GOOD,pool=self.active['pool'])

    def test_hybrid_requires_matching_rows(self):
        with self.assertRaises(ValueError):
            h.request(D,'hybrid',self.panel,answer=GOOD,pool=self.pool)

    def test_fresh_scores(self):
        menu=self.active['pool']
        body=json.loads(h.request(D,'hybrid',self.panel,answer=GOOD,pool=menu))
        text=body['messages'][-1]['content']
        for k,v in menu['choices'].items():
            self.assertIn(f"{k} ({v['passed']}/8) {v['source']}",text)
        self.assertNotIn('deterministic',text)

    def test_do_not_correct_without_new_rows(self):
        with self.assertRaises(ValueError):
            h.request(D,'diagnosis',ROWS,prior=GOOD)

    def test_no_model_for_ranking(self):
        with self.assertRaises(ValueError):
            h.selected(D,'det',dict(choice='A'),self.active['pool'])

    def test_no_rewrite_via_selector(self):
        with self.assertRaises(ValueError):
            h.selected(D,'hybrid',dict(choice='A',expression=SOURCE),self.active['pool'])

    def test_closed_grammar(self):
        for source in ['used ** 2','pos == 2','used / depth','bool(need)','True#','3','False\n']:
            with self.assertRaises(ValueError):
                h.tree(D,source)

    def test_no_gate_bypass(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'queues').mkdir()
            transport=Mock(side_effect=AssertionError)
            for arm in ('ai','hybrid'):
                q,rec,sub=t.propose(home,D,'active',arm,(self.panel,PROBE),dict(answer=GOOD,verified=False),
                                    self.active['pool'],transport)
                self.assertIsNone(sub)
                self.assertEqual(q.snapshot()['state'],'CANCELLED')
                self.assertEqual(rec['reason'],'UNVERIFIED_DIAGNOSIS')
            transport.assert_not_called()

    def test_timeout_no_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            (home/'queues').mkdir()
            transport=Mock(return_value=(None,'TIMEOUT'))
            q,rec,sub=t.propose(home,D,'active','ai',(self.panel,PROBE),dict(answer=GOOD,verified=True),
                                self.active['pool'],transport)
            self.assertIsNone(sub)
            self.assertEqual(q.snapshot()['state'],'BLOCKED')
            self.assertEqual(rec['reason'],'TIMEOUT')
            transport.assert_called_once()


class Acceptance(unittest.TestCase):
    def test_scope(self):
        plan=t.plan()
        self.assertEqual((plan['attempt_limit'],plan['max_calls']),(1,28))
        self.assertEqual((plan['common']['observations'],plan['common']['model_calls_max']),(2,3))
        self.assertEqual(plan['profile']['model'],'qwen2.5-coder:7b')
        self.assertEqual(plan['profile']['max_tokens'],512)
        self.assertEqual(plan['profile']['timeout'],300)
        self.assertEqual(sum(seq[0]=='active' for seq in h.ORDER.values()),2)

    def test_prediction(self):
        self.assertTrue(h.verified(D,GOOD,PROBE))
        for bad in [None,{},dict(GOOD,expected=True),dict(GOOD,cause='A'),dict(GOOD,expected=0),dict(GOOD,k=2)]:
            self.assertFalse(h.verified(D,bad,PROBE))

    def test_one_loss(self):
        self.assertEqual(h.decision(D,SOURCE,report(lost=1),EXP),'REGRESSION')

    def test_one_miss(self):
        self.assertEqual(h.decision(D,SOURCE,report(missing=1),EXP),'INCOMPLETE')

    def test_unequal_holdout(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,report(),EXP+[[0,2,3]])

    def test_duplicate_exposure(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,report(),EXP[:-1]+[EXP[0]])

    def test_changed_source(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE+' ',report(),EXP)

    def test_changed_grade(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,dict(report(),lost=False),EXP)

    def test_no_partial_catalog(self):
        with self.assertRaises(ValueError):
            c.entry(D,SOURCE,report(lost=1),EXP)

    def test_bounds(self):
        for domain,args in [('grant',[2,1,2]),('grant',[False,1,2]),('tail',[0,1,0]),('scan',[5,3,1]),('unpack',[3,5,1])]:
            with self.assertRaises(ValueError):
                c.valid(domain,args)

    def test_catalog(self):
        entry=c.entry(D,SOURCE,report(),EXP)
        idx=dict(schema=c.SCHEMA,prior={},entries={'grant_fixed_ai':entry,'grant_active_det':entry})
        self.assertFalse(c.lookup(idx,digest(idx),digest({}),None,D,[0,4,4])['result'])
        self.assertTrue(c.lookup(idx,digest(idx),digest({}),None,D,[0,3,4])['result'])
        with self.assertRaises(ValueError):
            c.lookup(idx,'x',digest({}),None,D,[0,3,4])

    def test_missing_tool(self):
        idx=dict(schema=c.SCHEMA,prior={},entries={})
        self.assertEqual(c.lookup(idx,digest(idx),digest({}),None,D,[0,3,4])['action'],'HOLD')

    def test_mismatched_role(self):
        idx=dict(schema=c.SCHEMA,prior={},entries={'scan_active_ai':c.entry(D,SOURCE,report(),EXP)})
        with self.assertRaises(ValueError):
            c.lookup(idx,digest(idx),digest({}),None,D,[0,3,4])


class Architecture(unittest.TestCase):
    def setUp(self):
        self.spec=a.read(a.ROOT/'docs/architecture-map.json')
        self.lines=(a.ROOT/'ARCHITECTURE.md').read_bytes().splitlines(keepends=True)
        self.reviews=[dict(page=r['page'],title=r['title'],status='partial',finding='x',gap='y',evidence='z')
                      for r in self.spec['pages']]

    def test_all_pages_and_sections(self):
        a.check_pages(self.spec['pages'],self.reviews)
        a.sections(self.lines,self.spec['sections'])
        self.assertEqual(len(self.spec['checks']),30)

    def test_missing_page(self):
        with self.assertRaises(ValueError):
            a.check_pages(self.spec['pages'],self.reviews[:-1])

    def test_deviation_requires_disposition(self):
        self.reviews[3]['status']='deviated'
        with self.assertRaises(ValueError):
            a.check_pages(self.spec['pages'],self.reviews)

    def test_change_in_body(self):
        self.lines[5]=b'Changed design.\n'
        with self.assertRaises(ValueError):
            a.sections(self.lines,self.spec['sections'])

    def test_added_heading(self):
        with self.assertRaises(ValueError):
            a.sections(self.lines+[b'## Unmapped\n'],self.spec['sections'])

    def test_silent_change(self):
        old=dict(version='1',ratings=dict.fromkeys(a.IDS,1),percentages={'overall':25})
        new=dict(old,version='2',baseline='1',ratings=dict(old['ratings'],E1=2),delta_pp={'overall':0})
        with self.assertRaises(ValueError):
            a.changes(old,new,dict(version='2',baseline='1',changes={}))

    def test_inflated_total(self):
        labels={k:x['label'] for k,x in self.spec['checks'].items()}
        rec=dict(ratings=dict.fromkeys(a.IDS,1),labels=labels,points=dict(E=10,O=10,T=10,overall=30),
                 total=31,max=120,percentages=dict(E=25,O=25,T=25,overall=25))
        with self.assertRaises(ValueError):
            a.ledger(rec,labels)
