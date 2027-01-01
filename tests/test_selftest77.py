"""Public feedback, one correction, reviewed handoffs and separate experiment strata."""
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from collections import Counter
from aura import selftest77 as h, catalog77
from aura.engineering import digest
from aura.queue import Queue
from tools import trial77 as trial, trial75 as protocol, outcomes77
from tools.trace66 import write
from tools.catalog77 import PROBES

D='signmag'
def measured(x):
    n,f,v=x
    return x+[v==(n if n<f else n-2*f),v==(n if n<f else f-n)]

ROWS=list(map(measured,h.INPUTS[D]))
PROBE=measured(trial.PROBES[D])
OLD=h.SEEDS[D]
NEW='value == (flag - code if code >= flag else code)'
REPORT=h.observe(D,ROWS,OLD)

def grade(old=OLD,new=NEW,loss=0,missing=0):
    def part(n,m):
        return dict(total=n,gained=m-missing,retained=n-m-loss,lost=loss,still_failed=missing,
                    passed=n-loss-missing,errors=0)
    return dict(**part(8060,80),heldout=part(8051,76),status='FAIL' if loss or missing else 'PASS',
                source_sha256=h.tools70.fingerprint(new),old_sha256=h.tools70.fingerprint(old))


class PublicCheck(unittest.TestCase):
    def test_separate_controls(self):
        self.assertFalse(set(h.FRESH)&set(h.HISTORY))
        self.assertEqual(sum(h.TOTALS[d] for d in h.FRESH),385486)
        self.assertEqual(sum(h.TOTALS[d] for d in h.HISTORY),40233)

    def test_counterbalanced(self):
        for cases in (h.FRESH,h.HISTORY):
            for i in range(3):
                self.assertEqual(set(Counter(h.ORDER[d][i] for d in cases).values()),{len(cases)//3})

    def test_sets_disjoint(self):
        for d,rows in h.INPUTS.items():
            self.assertEqual(len(set(map(tuple,rows))),8)
            self.assertNotIn(trial.PROBES[d],rows)

    def test_visible_failure(self):
        self.assertTrue(REPORT['eligible'])
        self.assertEqual(REPORT['failed'][0],1)

    def test_clean(self):
        self.assertFalse(h.observe(D,ROWS,NEW)['eligible'])

    def test_private_only_miss_gets_no_call(self):
        source=NEW+' and code != 2 * (2 + 2 + 1)'
        self.assertNotEqual(h.outputs(D,source,[PROBE])[0],PROBE[-1])
        check=h.observe(D,ROWS,source)
        self.assertFalse(check['eligible'])
        for method in h.METHODS:
            with self.assertRaises(ValueError):
                h.prompt(D,ROWS,method,check)

    def test_bad_type(self):
        check=h.observe(D,ROWS,'code')
        self.assertEqual(check['results'],[None]*8)
        self.assertTrue(check['eligible'])

    def test_bad_math(self):
        check=h.observe(D,ROWS,'code // 0 == 1')
        self.assertEqual(check['failed'],list(range(1,9)))

    def test_no_grammar_execution(self):
        check=h.observe(D,ROWS,'abs(value) == 1')
        self.assertEqual(check['status'],'GRAMMAR')
        issues=h.feedback(D,ROWS,check,'hybrid')['disallowed']
        self.assertIn('Call',issues)
        self.assertNotIn('Expression',issues)

    def test_grammar_diagnostic(self):
        for raw,issue in [('3 == 3','invalid literal'),('oops','unknown name'),('1 # no','comment'),('num ==','invalid syntax')]:
            self.assertIn(issue,h.feedback(D,ROWS,h.observe(D,ROWS,raw),'hybrid')['disallowed'])

    def test_reject_type_coercion(self):
        for index in (-2,-1):
            rows=copy.deepcopy(ROWS)
            rows[1][index]=int(rows[1][index])
            with self.assertRaises(ValueError):
                h.observe(D,rows,NEW)

    def test_wrong_seed(self):
        bad=copy.deepcopy(ROWS)
        bad[0][-2]=not bad[0][-2]
        with self.assertRaises(ValueError):
            h.public_panel(D,bad)

    def test_wrong_order(self):
        with self.assertRaises(ValueError):
            h.public_panel(D,ROWS[::-1])

    def test_invalid_wire(self):
        for answer in [None,'',3,True,'A'*513,'é','x\ny']:
            self.assertEqual(h.recognized({'answer':answer})[1],'INVALID_RESPONSE')

    def test_explicit_abstain(self):
        self.assertEqual(h.recognized({'answer':'ABSTAIN'}),(None,'ABSTAINED'))

    def test_extra_field(self):
        self.assertEqual(h.recognized(dict(answer=OLD,score=1)),(None,'INVALID_RESPONSE'))

    def test_wrong_domain(self):
        with self.assertRaises(ValueError):
            h.observe('serpent',ROWS,OLD)


class Prompt(unittest.TestCase):
    def test_blind(self):
        raw=h.providers._decode(h.prompt(D,ROWS))
        self.assertNotIn('First draft',raw['messages'][1]['content'])
        self.assertNotIn('feedback',raw['messages'][1]['content'])

    def test_control_only(self):
        self.assertFalse(h.feedback(D,ROWS,REPORT,'plain'))
        text=h.providers._decode(h.prompt(D,ROWS,'plain',REPORT))['messages'][1]['content']
        self.assertNotIn('Public test feedback',text)
        self.assertIn('First draft: '+OLD,text)

    def test_first_failure_only(self):
        note=h.feedback(D,ROWS,REPORT,'exact')
        self.assertEqual(note,dict(row=1,inputs=dict(code=4,flag=4,value=0),actual=False,required=True))

    def test_trace(self):
        note=h.feedback(D,ROWS,REPORT,'hybrid')
        self.assertEqual(note['failed_rows'],REPORT['failed'])
        self.assertEqual(note['outputs_by_row'],REPORT['results'])
        self.assertNotIn(note['preserve_row'],REPORT['failed'])
        self.assertLessEqual(len(note['independent_subexpressions']),6)

    def test_trace_math_error(self):
        self.assertTrue(any(v is None for _,v in h.trace(D,'code // 0 == 1',ROWS[0][:-2])))

    def test_trace_is_not_an_execution_claim(self):
        facts=h.trace(D,'True if flag else value // 0 == 2',ROWS[0][:-2])
        self.assertIn(['value // 0',None],facts)

    def test_all_misses(self):
        facts=h.feedback(D,ROWS,h.observe(D,ROWS,'value'),'hybrid')
        self.assertNotIn('preserve_row',facts)

    def test_same_model_caps(self):
        for m in h.METHODS:
            body=h.providers._decode(h.prompt(D,ROWS,m,REPORT))
            self.assertEqual(body['model'],'qwen2.5-coder:7b')
            self.assertEqual(body['options'],dict(temperature=0,num_predict=512))
            self.assertEqual(body['format'],h.FORMAT)

    def test_no_private_information(self):
        for m in h.METHODS:
            text=h.providers._decode(h.prompt(D,ROWS,m,REPORT))['messages'][1]['content']
            self.assertNotIn(json.dumps(PROBE[:-2],separators=(',',':'))[:-1],text)
            self.assertNotIn(NEW,text)
            self.assertNotIn('hidden',text.lower())

    def test_reject_altered_trace(self):
        for k,v in [('results',[]),('eligible',False),('failed',[2]),('draft',NEW),('panel','x'),('domain','center')]:
            with self.assertRaises(ValueError):
                h.feedback(D,ROWS,dict(REPORT,**{k:v}),'hybrid')

    def test_no_foreign_strategy(self):
        with self.assertRaises(ValueError):
            h.feedback(D,ROWS,REPORT,'other')


class Review(unittest.TestCase):
    def test_preserve_seed(self):
        self.assertEqual(trial.resolve(D,NEW,OLD,grade(loss=1),grade(missing=1)),'REGRESSION')

    def test_preserve_draft(self):
        self.assertEqual(trial.resolve(D,NEW,OLD,grade(missing=1),grade(loss=1)),'REGRESSION')

    def test_bad_counts(self):
        with self.assertRaises(ValueError):
            trial.resolve(D,NEW,OLD,grade(),grade(loss=1))

    def test_wrong_reference(self):
        with self.assertRaises(ValueError):
            trial.resolve(D,NEW,'True',grade(),grade())

    def test_wrong_patch(self):
        with self.assertRaises(ValueError):
            trial.resolve(D,'True',OLD,grade(),grade())

    def test_full_proof(self):
        self.assertEqual(trial.resolve(D,NEW,OLD,grade(),grade()),'PASS')

    def test_grammar_has_no_executable_baseline(self):
        self.assertEqual(trial.resolve(D,NEW,'invalid)',grade(),None),'PASS')

    def test_wrong_hidden_total(self):
        g=grade()
        g['heldout']['total']+=1
        with self.assertRaises(ValueError):
            h.verdict(D,OLD,NEW,g)

    def test_limit(self):
        self.assertEqual(trial.plan()['max_calls'],33)
        self.assertEqual(trial.plan(False)['max_calls'],24)
        self.assertEqual(h.CONFIG['timeout'],300)

    def test_wrong_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            write(home/'plan.json',trial.plan())
            with patch.object(trial,'ask') as call:
                with self.assertRaises(ValueError):
                    trial.collect(home,approval='obsolete')
                call.assert_not_called()

    def test_cannot_respend(self):
        with tempfile.TemporaryDirectory() as tmp:
            home=Path(tmp)
            write(home/'plan.json',trial.plan())
            write(home/'lock.json',{})
            with patch.object(trial,'prepare'),patch.object(trial,'seal',return_value='pin'),patch.object(trial,'ask') as c:
                with self.assertRaises(FileExistsError):
                    trial.collect(home,approval=digest(trial.plan()))
                c.assert_not_called()

    def test_held_limit_continues(self):
        self.assertEqual(trial.plan()['ceilings']['corrections'],1)
        for d in h.FRESH:
            self.assertEqual(set(h.ORDER[d]),set(h.METHODS))

    def test_authority(self):
        with tempfile.TemporaryDirectory() as tmp:
            role='signmag_exact'
            q=Queue(Path(tmp)/'run.db')
            q.create(h.manifest(D,ROWS,'exact',PROBE),cap=1,attempt_limit=1)
            with self.assertRaises(ValueError):
                protocol.begin(q,role,'repair')
            t=protocol.begin(q,role,'selftest')
            protocol.handoff(q,role,'selftest',t,dict(REPORT,method='exact'))
            self.assertEqual(h.reviewed(q,D,ROWS,'exact',OLD),REPORT)
            for method,raw in [('plain',OLD),('exact',NEW)]:
                with self.assertRaises(ValueError):
                    h.reviewed(q,D,ROWS,method,raw)
            ticket=protocol.begin(q,role,'repair')
            files={D+'.py':h.routine(D,NEW)}
            self.assertEqual(protocol.submit(q,role,'repair',ticket,files)['status'],'PASS')
            q.join('integration')
            self.assertEqual(q.snapshot()['state'],'READY_FOR_REVIEW')


class Threshold(unittest.TestCase):
    def score(self,active,plain,visible,recovered):
        return outcomes77.coaching(dict(wins=dict(plain=plain,hybrid=active,exact=[]),
                          recovered=dict(hybrid=recovered,exact=[]),semantic=visible))

    def test_needs_net_win(self):
        self.assertFalse(self.score([D],['gate'],[D],[D]))

    def test_syntax_excluded(self):
        self.assertFalse(self.score([D],[],[],[D]))

    def test_already_correct_excluded(self):
        self.assertFalse(self.score([D],[],[D],[]))

    def test_same_recovery(self):
        self.assertFalse(self.score([D,'gate'],[D],[D],[D]))

    def test_fresh_advantage(self):
        self.assertEqual(self.score([D],[],[D],[D]),{'hybrid':[D]})

    def test_retained_tool(self):
        raw=dict(source=NEW,parameters=h.NAMES[D],contract=h.CONTRACTS[D],version='0.7.7',
                 domain=D,role=D+'_hybrid',source_sha256=h.tools70.fingerprint(NEW))
        index=dict(schema=catalog77.SCHEMA,prior={},entries={D:raw})
        with patch.object(catalog77.catalog76,'lookup',return_value={'reason':'MISSING_TOOL','action':'HOLD'}):
            def lookup(args):
                return catalog77.lookup(index,digest(index),digest({}),None,None,None,None,D,args)
            self.assertTrue(lookup(PROBES[D][0])['result'])
            self.assertFalse(lookup(PROBES[D][1])['result'])
            with self.assertRaises(ValueError):
                lookup([4,4,True])


class MixedMissions(unittest.TestCase):
    def test_limit_closes_one_task_and_moves_to_next(self):
        limited='gate'
        def instrument(x):
            sample,threshold,output=x
            result=sample-threshold if sample>threshold else sample+threshold if sample < -threshold else 0
            return x+[output==(sample if abs(sample)>threshold else 0),output==result]
        spec=trial.plan(False)
        spec['domains']=[limited,D]
        inputs={limited:([instrument(x) for x in h.INPUTS[limited]],instrument(trial.PROBES[limited]),None),
                D:(ROWS,PROBE,None)}
        def provider(key,*args):
            if key==limited+'_initial':
                return None,'LIMIT_REACHED'
            self.assertEqual(key,D+'_initial')
            return dict(answer=NEW),'OK'
        with tempfile.TemporaryDirectory() as temp,patch.object(trial,'oracle',return_value=grade()):
            out=trial.execute(Path(temp),None,spec,inputs,provider)
        self.assertEqual(out['calls'],['gate_initial','signmag_initial'])
        for method in h.METHODS:
            held=out['results'][limited+'_'+method]
            self.assertEqual((held['reason'],held['queue']),('LIMIT_REACHED','BLOCKED'))
            self.assertEqual(out['results'][D+'_'+method]['outcome'],'PASS')

    def test_malformed_trace_cannot_override_measurements(self):
        changed=copy.deepcopy(REPORT)
        changed['results'][0]=not changed['results'][0]
        with self.assertRaises(ValueError):
            h.prompt(D,ROWS,'exact',changed)

    def test_grammar_detail_does_not_supply_replacement(self):
        check=h.observe(D,ROWS,'abs(code) == 1')
        self.assertEqual(set(h.feedback(D,ROWS,check,'exact')),{'error'})
        self.assertNotIn(NEW,str(h.feedback(D,ROWS,check,'hybrid')))

    def test_rewrite_needs_same_request_body(self):
        self.assertNotEqual(h.prompt(D,ROWS,'exact',REPORT),h.prompt(D,ROWS,'hybrid',REPORT))
        with self.assertRaises(ValueError):
            h.prompt(D,ROWS,'plain',dict(REPORT,source='other'))

    def test_frozen_approval_differs_with_calibration(self):
        self.assertNotEqual(digest(trial.plan()),digest(trial.plan(False)))
