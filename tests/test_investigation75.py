from itertools import combinations
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from aura import investigation75 as h,evidence75 as guard,catalog75 as c
from aura.engineering import digest
from aura.queue import ready
from tools import trial75 as t

D='jitter'
SOURCE=h.ALTERNATIVES[D]['A']


def measured(x):
    sample,target,radius=x
    return x+[sample==target,sample in range(target-radius,target+radius+1)]


ROWS=[measured(x) for x in h.INPUTS[D][:6]]
PROBE=measured(h.INPUTS[D][-1])
EXP=h.INPUTS[D]+[[1,3,2],[0,31,3]]


def verdict(raw=SOURCE,lost=0,missing=0):
    def counts(n,m):
        return dict(total=n,gained=m-missing,lost=lost,retained=n-m-lost,still_failed=missing,
                    passed=n-lost-missing,errors=0)
    return dict(**counts(9216,2064),heldout=counts(9207,2060),status='FAIL' if lost+missing else 'PASS',
                source_sha256=h.tools70.fingerprint(raw),old_sha256=h.tools70.fingerprint(h.SEEDS[D]))


def step(x):
    return dict(input=x,row=measured(x),predictions=h.predictions(D,x),novel=1)


class Questions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel=h.investigate(D,'active',ROWS,measured)
        cls.fixed=h.investigate(D,'fixed',ROWS,measured)

    def test_grids(self):
        self.assertEqual({d:len(set(h.space(d))) for d in h.NAMES},h.TOTALS)
        self.assertEqual(sum(h.TOTALS.values()),99591)

    def test_initial_ambiguity(self):
        for d in h.NAMES:
            counts=h.scores(d,[x+[None,y] for x,y in zip(h.INPUTS[d][:6],h.outputs(
                d,h.ALTERNATIVES[d][h.CORRECT[d]],[x+[None,None] for x in h.INPUTS[d][:6]]))])
            self.assertEqual(list(counts.values()),[6]*4)
            self.assertNotEqual(h.rank(d,counts),h.CORRECT[d])

    def test_query_cost(self):
        sensor=Mock(side_effect=measured)
        panel=h.investigate(D,'active',ROWS,sensor)
        self.assertLessEqual(sensor.call_count,2)
        self.assertEqual(len(panel['steps']),sensor.call_count)

    def test_distinct_legal_inputs(self):
        for p in [self.fixed,self.panel]:
            seen=set(map(tuple,h.INPUTS[D]))
            for item in p['steps']:
                x=tuple(item['input'])
                self.assertIn(x,h.space(D))
                self.assertNotIn(x,seen)
                seen.add(x)

    def test_maximizes_novel_splits(self):
        grid=sorted([list(x) for x in h.space(D) if list(x) not in h.INPUTS[D]],key=lambda x:digest([D,x]))
        blanks=[x+[None,None] for x in grid]
        columns={k:h.outputs(D,src,blanks) for k,src in h.ALTERNATIVES[D].items()}
        seen=set()
        for item in self.panel['steps']:
            pairs=set(combinations(item['leaders'],2))-seen
            gain=[sum(columns[l][i]!=columns[r][i] for l,r in pairs) for i in range(len(grid))]
            self.assertEqual(max(gain),item['novel'])
            self.assertGreater(item['novel'],0)
            self.assertEqual(grid[gain.index(max(gain))],item['input'])
            seen.update((l,r) for l,r in pairs if item['predictions'][l]!=item['predictions'][r])

    def test_stop_on_agreement(self):
        from unittest.mock import patch
        with patch.dict(h.ALTERNATIVES,{D:dict.fromkeys('ABCD',SOURCE)}):
            sensor=Mock(side_effect=AssertionError)
            self.assertFalse(h.investigate(D,'active',ROWS,sensor)['steps'])
            sensor.assert_not_called()

    def test_fixed_order(self):
        grid=sorted([list(x) for x in h.space(D) if list(x) not in h.INPUTS[D]],key=lambda x:digest([D,x]))
        self.assertEqual(grid[:2],[r['input'] for r in self.fixed['steps']])

    def test_sensor_rebind(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'active',ROWS,lambda x:ROWS[0])

    def test_wrong_measurement(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'active',ROWS,lambda x:x+[not measured(x)[-2],True])

    def test_forbidden_policies(self):
        with self.assertRaises(ValueError):
            h.investigate(D,'oracle',ROWS,measured)

    def test_call_ceiling(self):
        self.assertEqual(t.plan()['max_calls'],28)
        self.assertEqual(t.plan()['common']['observations'],2)
        self.assertEqual(t.plan()['common']['submissions'],1)
        self.assertEqual(h.CONFIG['model'],'qwen2.5-coder:7b')
        self.assertEqual(h.CONFIG['timeout'],300)

    def test_diagnosis_no_source(self):
        for stage,panel,prior in [('initial',None,None),('diagnosis',self.panel,'C')]:
            body=json.loads(h.request(D,stage,ROWS,panel=panel,prior=prior))
            self.assertEqual(body['options'],dict(num_predict=512,temperature=0))
            self.assertNotIn(SOURCE,body['messages'][1]['content'])

    def test_cross_domain(self):
        with self.assertRaises(ValueError):
            h.request('prescale','diagnosis',ROWS,panel=self.panel,prior='A')

    def test_no_model_for_deterministic(self):
        with self.assertRaises(ValueError):
            h.select(D,'det',{'choice':'B'},self.panel)

    def test_no_edit_for_selector(self):
        with self.assertRaises(ValueError):
            h.select(D,'hybrid',dict(choice='A',expression=SOURCE),self.panel)

    def test_writer_grammar(self):
        for wrong in ['sum(sample)','other == 1','target ** 2','1 / target','True#','3']:
            with self.assertRaises(ValueError):
                h.select(D,'ai',dict(expression=wrong),self.panel)

    def test_no_repair_on_incorrect_diagnosis(self):
        bad=h.adjudicate(D,'C',dict(choice='C',witness=0),self.panel)
        with self.assertRaises(ValueError):
            h.request(D,'ai',ROWS,panel=self.panel,decision=bad)


class Decisions(unittest.TestCase):
    def setUp(self):
        self.panel=dict(domain=D,policy='active',steps=[step([5,7,2]),step([3,9,1])],public=digest(ROWS))

    def decide(self,old='C',new='A',n=1):
        return guard.resolve(D,old,dict(choice=new,witness=n),self.panel)

    def test_change_with_citation(self):
        result=self.decide()
        self.assertEqual(result['status'],'SUPPORTED_CHANGE')
        self.assertTrue(result['verified'])
        self.assertEqual(result['proof'],dict(witness=1,input=[5,7,2],previous=False,replacement=True,required=True))

    def test_no_change_with_irrelevant_citation(self):
        result=self.decide(n=2)
        self.assertEqual(result['status'],'UNSUPPORTED_CHANGE')
        self.assertEqual(result['effective'],'C')
        self.assertFalse(result['verified'])

    def test_both_observations_required(self):
        self.assertFalse(self.decide(new='B')['verified'])
        self.assertEqual(self.decide(new='B')['status'],'UNSUPPORTED_CHANGE')

    def test_preserve_correct(self):
        r=self.decide('A','C',1)
        self.assertEqual(r['effective'],'A')
        self.assertTrue(r['verified'])
        self.assertIsNone(r['proof'])

    def test_uncited_change(self):
        self.assertFalse(self.decide(n=0)['verified'])

    def test_unchanged_with_zero(self):
        self.assertEqual(self.decide('A','A',0)['status'],'KEPT')

    def test_preserved_original_failure(self):
        before=h.adjudicate(D,'A',dict(choice='A',witness=1),self.panel)
        self.assertEqual(before['status'],'INVALID_REVISION')
        self.assertFalse(before['verified'])

    def test_unchanged_with_confirmation(self):
        r=self.decide('A','A',1)
        self.assertEqual(r['status'],'CONFIRMED')
        self.assertTrue(r['verified'])
        self.assertEqual(r['revision']['witness'],1)

    def test_same_wrong_choice(self):
        self.assertFalse(self.decide('C','C',1)['verified'])

    def test_nonexistent_confirmation(self):
        for x in [False,True,'1',3,-1,1.5,None]:
            self.assertFalse(self.decide('A','A',x)['verified'])

    def test_extra_fields(self):
        r=guard.resolve(D,'A',dict(choice='A',witness=1,extra=0),self.panel)
        self.assertFalse(r['verified'])

    def test_changed_observation(self):
        self.panel['steps'][0]['row'][-1]=False
        with self.assertRaises(ValueError):
            self.decide()

    def test_changed_input(self):
        self.panel['steps'][0]['input'][0]=4
        with self.assertRaises(ValueError):
            self.decide()

    def test_changed_prediction(self):
        self.panel['steps'][0]['predictions']['C']=True
        with self.assertRaises(ValueError):
            self.decide()

    def test_no_duplicate_witnesses(self):
        self.panel['steps'][1]=self.panel['steps'][0]
        with self.assertRaises(ValueError):
            self.decide()

    def test_probe_cannot_be_witness(self):
        self.panel['steps'][0]=step(PROBE[:-2])
        with self.assertRaises(ValueError):
            self.decide()


class Queued(unittest.TestCase):
    def setUp(self):
        home=tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.role='jitter_active_ai'
        self.q,self.rec,self.ticket=t.new_lane(Path(home.name),D,'active','ai',ROWS,PROBE)

    def test_dependency_order(self):
        self.assertEqual(ready(self.q.snapshot()),[])
        with self.assertRaises(ValueError):
            t.begin(self.q,self.role,'repair')

    def test_cannot_read_unchecked_measurements(self):
        with self.assertRaises(ValueError):
            h.verified_record(self.q,'investigate')

    def test_blocked_predecessor(self):
        t.fail(self.q,self.role,'investigate',self.ticket)
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')
        self.assertEqual(self.q.snapshot()['tasks']['repair']['attempt'],0)

    def test_qa_checks_measurements(self):
        panel=h.investigate(D,'active',ROWS,measured)
        panel['steps'][0]['row'][-1]=not panel['steps'][0]['row'][-1]
        r=t.submit(self.q,self.role,'investigate',self.ticket,h.artifact('investigate',panel))
        self.assertEqual(r['status'],'FAIL')
        self.assertEqual(self.q.snapshot()['state'],'BLOCKED')

    def test_ordinary_verified_handoff(self):
        panel=h.investigate(D,'active',ROWS,measured)
        t.handoff(self.q,self.role,'investigate',self.ticket,panel)
        self.assertEqual(ready(self.q.snapshot()),['diagnose'])
        ticket=t.begin(self.q,self.role,'diagnose')
        diag=guard.record(self.q,D,'A',dict(choice='A',witness=1))
        t.handoff(self.q,self.role,'diagnose',ticket,diag)
        self.assertEqual(ready(self.q.snapshot()),['repair'])
        ticket=t.begin(self.q,self.role,'repair')
        with self.assertRaises(ValueError):
            guard.repair_request(self.q,D,'ai',ROWS[::-1])
        req=guard.repair_request(self.q,D,'ai',ROWS)
        self.assertNotIn(SOURCE,json.loads(req)['messages'][1]['content'])
        verdict=t.submit(self.q,self.role,'repair',ticket,{D+'.py':h.routine(D,SOURCE)})
        self.assertEqual(verdict['status'],'PASS')
        self.q.join('integration')
        self.assertEqual(self.q.snapshot()['state'],'READY_FOR_REVIEW')

    def test_changed_receipt(self):
        panel=h.investigate(D,'active',ROWS,measured)
        t.handoff(self.q,self.role,'investigate',self.ticket,panel)
        state=self.q.snapshot()
        state['tasks']['investigate']['proposal']['files']=h.artifact('investigate',{})
        with self.assertRaises(ValueError):
            h.verified_record(Mock(snapshot=lambda:state),'investigate')

    def test_deterministic_needs_only_inquiry(self):
        jobs=h.manifest(D,'fixed','det',ROWS,PROBE)['jobs']
        self.assertEqual(jobs['repair']['needs'],['investigate'])
        self.assertNotIn('diagnose',jobs)


class Verification(unittest.TestCase):
    def test_one_loss(self):
        self.assertEqual(h.decision(D,SOURCE,verdict(lost=1),EXP),'REGRESSION')

    def test_one_miss(self):
        self.assertEqual(h.decision(D,SOURCE,verdict(missing=1),EXP),'INCOMPLETE')

    def test_common_union(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,verdict(),EXP[:-1]+[EXP[0]])

    def test_probe_in_union(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE,verdict(),EXP[:6]+[[7,3,3]]+EXP[7:])

    def test_wrong_source(self):
        with self.assertRaises(ValueError):
            h.decision(D,SOURCE+' ',verdict(),EXP)

    def test_reuse_prohibited_after_regression(self):
        with self.assertRaises(ValueError):
            c.entry(D,SOURCE,verdict(lost=1),EXP)

    def test_four_inputs(self):
        c.valid('strobe',[1,15,3,16])
        c.valid('stride',[7,10,11,94])

    def test_boundary_validation(self):
        for d,x in [('stride',[0,1,1,0]),('strobe',[0,0,3,3]),(D,[False,1,2]),('prescale',[0,1,2]),('stride',[0,1,1])]:
            with self.assertRaises(ValueError):
                c.valid(d,x)

    def test_pinned_lookup(self):
        e=c.entry(D,SOURCE,verdict(),EXP)
        idx=dict(schema=c.SCHEMA,prior={},entries={'jitter_active_det':e})
        result=c.lookup(idx,digest(idx),digest({}),None,None,D,[2,10,8])
        self.assertIs(result['result'],True)
        with self.assertRaises(ValueError):
            c.lookup(idx,'wrong',digest({}),None,None,D,[2,10,8])
