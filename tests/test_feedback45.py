"""No model calls. Only a toy increment module ever enters these workflow tests."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import feedback as fb, paired_budget as budget, paired_model as model
from aura.dialogue import read
from aura.engineering import digest, run_suite
from tests.test_comparison44 import RIGHT, write_fixture
from tools import feedback45 as trial

WRONG = 'def increment(n):\n    return n\n'


def answer(body, role, code=WRONG, cause='Increment was omitted.'):
    reply = dict(source=code)
    if role=='repair':
        reply['cause']=cause
    return dict(name=role,request=deepcopy(body),state='RECEIVED',elapsed=3.5,
                response=dict(model=model.MODEL,prompt_eval_count=104,prompt_eval_cached_count=0,
                              eval_count=38,done=True,done_reason='stop',
                              message=dict(role='assistant',content=json.dumps(reply))))


class Meter(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as folder:
            write_fixture(Path(folder))
            cls.job = trial.assignment(Path(folder))[1]
        cls.files={'inc.py':WRONG}
        cls.draft=fb.request(cls.job,'draft',[])
        cls.rows=[]
        fb.interpret(cls.job,'draft',cls.draft,answer(cls.draft[1],'draft'),cls.rows,None)
        cls.raw=run_suite(cls.files,cls.job['public'],public_details=True)
        cls.baseline=run_suite(cls.job['files'],cls.job['public'])
        cls.sample=fb.checked(cls.raw,cls.files,cls.job['public'],cls.baseline,public=True)
        cls.repair=fb.request(cls.job,'repair',cls.rows,cls.files,cls.sample)

    def test_no_crossover(self):
        job=dict(self.job,private={'secret.py':'private instruction'}, instructions='hidden')
        self.assertEqual(self.draft,fb.request(job,'draft',[]))
        pair=fb.request(job,'repair',self.rows,self.files,dict(self.sample,review='private'))
        self.assertEqual(pair,self.repair)
        prompt=pair[1]['messages'][1]['content']
        self.assertIn(WRONG,prompt)
        self.assertIn('2 != 3',prompt)
        self.assertIn('increment(2)',prompt)
        self.assertNotIn('Traceback',prompt)
        self.assertNotIn('observations',self.baseline)

    def test_count_type_drift(self):
        for key,value in [('runner_exit',False),('errors',False),('ran',1.0),('skipped',False),
                          ('expected',False),('unexpected',False),('failures',1.0)]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                fb.checked(dict(self.raw,**{key:value}),self.files,self.job['public'],self.baseline,public=True)

    def test_changed_failure_or_false_success(self):
        for field,value in [('ran',0),('errors',15),('failed_ids',[]),('ids',[]),
                            ('status','PASS'),('status','ERROR'),('observations',[]),
                            ('source','stale'),('suite','other')]:
            with self.subTest(key=field), self.assertRaises(ValueError):
                fb.request(self.job,'repair',self.rows,self.files,dict(self.sample,**{field:value}))

    def test_unexpected_allocation(self):
        for profile,body in [(500,500),(416,500),(417,417),(416,416.0)]:
            pair=deepcopy(self.repair)
            pair[0]['max_tokens']=profile
            pair[1]['options']['num_predict']=body
            call=answer(pair[1],'repair',RIGHT)
            r=fb.interpret(self.job,'repair',pair,call,list(self.rows),self.files)
            self.assertEqual(r['state'],'UNVERIFIED_METER')

    def test_meter_failures(self):
        for field,value in [('prompt_eval_cached_count',1), ('prompt_eval_count',0),
                            ('eval_count',353),('model','other'),('truncated',True)]:
            call=answer(self.draft[1],'draft')
            call['response'][field]=value
            self.assertEqual(fb.interpret(self.job,'draft',self.draft,call,[],None)['state'],
                             'UNVERIFIED_METER')

    def test_partial_or_no_functional_repair(self):
        for code,stop in [(RIGHT,None),(RIGHT,'length'),(WRONG,'stop'),(WRONG+'# comment','stop')]:
            call=answer(self.repair[1],'repair',code)
            if stop is None:
                del call['response']['done_reason']
            else:
                call['response']['done_reason']=stop
            rows=list(self.rows)
            self.assertEqual(fb.interpret(self.job,'repair',self.repair,call,rows,self.files)['state'],
                             'INVALID_REPLY')
            self.assertEqual(len(rows),2)

    def test_aggregate_cap(self):
        for extra in [-1,0,1]:
            rows=[dict(role=role, max_output=cap, timeout_seconds=seconds, input_tokens=1152,
                       output_tokens=cap, elapsed_seconds=seconds)
                  for role,(cap,seconds) in fb.LIMITS[fb.ARM].items()]
            rows[-1]['input_tokens']+=extra
            if extra>0:
                with self.assertRaises(ValueError):
                    budget.charge(fb.ARM,rows,limits=fb.LIMITS)
            else:
                m=budget.charge(fb.ARM,rows,limits=fb.LIMITS)
                self.assertEqual((m['combined_tokens'],m['output_tokens'],m['elapsed_seconds']),
                                 (3072+extra,768,600))

    def test_shrink_or_stop_before_inference(self):
        for size in [130,1130,3000]:
            code={'inc.py':WRONG+'#'+'é'*size}
            observed=dict(self.sample,source=digest(code))
            if size==3000:
                with self.assertRaises(ValueError):
                    fb.request(self.job,'repair',self.rows,code,observed)
                continue
            profile,body=fb.request(self.job,'repair',self.rows,code,observed)
            self.assertLessEqual(142+model.bound(body)+profile['max_tokens'],3072)
            self.assertEqual(profile['max_tokens']<416,size==1130)
            self.assertIn(code['inc.py'],body['messages'][1]['content'])


class Flow(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p=Path(temp.name)/'toy'
        self.root=Path(temp.name)/'run'
        write_fixture(self.p)
        self.scope=digest(trial.preview(self.p))
        self.draft=WRONG
        self.repair=RIGHT
        self.cause='Adding zero left n unchanged.'
        self.calls=[]
        self.runtime=patch.object(trial,'runtime').start()
        self.transport=patch.object(trial,'timed_call',side_effect=self.reply).start()
        self.addCleanup(patch.stopall)

    def reply(self,profile,body,role,deadline):
        self.calls.append(role)
        return answer(body,role,getattr(self,role),self.cause)

    def lock(self):
        trial.lock(self.p,self.root,self.scope,'yes')

    def submit(self,stage):
        trial.generate(self.p,self.root,stage)
        packet=trial.inspect(self.p,self.root)
        return packet['subject']

    def exercise(self,stage):
        trial.review(self.p,self.root,stage,self.submit(stage),True,'Pure increment calculation.')
        return trial.public(self.p,self.root,stage,trusted=True)

    def finish(self):
        trial.close(self.p,self.root)
        return trial.grade(self.p,self.root,trusted=True)

    def test_corrects_then_replays_without_new_calls(self):
        self.lock()
        first=self.exercise('draft')
        self.assertEqual(first['action'],'GENERATE')
        self.assertEqual(first['result']['status'],'FAIL')
        self.assertEqual(self.exercise('repair')['action'],'CLOSE')
        report=self.finish()
        self.assertEqual(report['result'],'PASS')
        self.assertEqual(report['diagnosis'],'RECORDED_UNVERIFIED')
        self.assertEqual(report['measured']['combined_tokens'],284)
        self.assertEqual(len(report['restored']),3)
        self.assertEqual(report,trial.grade(self.p,self.root,trusted=True))
        self.assertEqual(self.calls,['draft','repair'])

    def test_no_consent_or_wrong_hash(self):
        for reply,scope in [('no',self.scope),('yes if',self.scope),('yes','stale')]:
            with self.assertRaises(ValueError):
                trial.lock(self.p,self.root,scope,reply)
        self.assertFalse(self.root.exists())
        self.transport.assert_not_called()

    def test_hidden_change_stops_dispatch(self):
        self.lock()
        (self.p/'private/test_inc.py').write_text('# different')
        with self.assertRaises(ValueError):
            trial.generate(self.p,self.root,'draft')
        self.transport.assert_not_called()

    def test_inspection_and_exact_subject_required(self):
        self.lock()
        sub=self.submit('draft')
        with self.assertRaises(ValueError):
            trial.public(self.p,self.root,'draft',trusted=True)
        with self.assertRaises(ValueError):
            trial.review(self.p,self.root,'draft','different',True,'Wrong file')
        trial.review(self.p,self.root,'draft',sub,True,'Approved toy.')
        with self.assertRaises(ValueError):
            trial.public(self.p,self.root,'draft')

    def test_refusal_ends_attempt(self):
        self.lock()
        trial.review(self.p,self.root,'draft',self.submit('draft'),False,'Declined')
        with patch.object(trial,'run_suite') as runner:
            report=self.finish()
            runner.assert_not_called()
        self.assertEqual(report['result'],'INCONCLUSIVE')

    def test_success_conserves_unspent_budget(self):
        self.draft=RIGHT
        self.lock()
        self.exercise('draft')
        with self.assertRaises(ValueError):
            self.submit('repair')
        r=self.finish()
        self.assertEqual((r['result'],r['measured']['calls'],r['diagnosis']),('PASS',1,'NOT_REQUESTED'))

    def test_public_pass_does_not_authorise_private_hint(self):
        self.draft='def increment(n): return 3\n'
        self.lock()
        self.assertEqual(self.exercise('draft')['action'],'CLOSE')
        self.assertEqual(self.finish()['result'],'FAIL')
        with self.assertRaises(ValueError):
            self.submit('repair')
        self.assertEqual(self.calls,['draft'])

    def test_failed_draft_blocks_grade_until_frozen(self):
        self.lock()
        self.exercise('draft')
        with self.assertRaises(ValueError):
            trial.close(self.p,self.root)
        self.exercise('repair')
        with self.assertRaises(FileNotFoundError):
            trial.grade(self.p,self.root,trusted=True)
        self.assertFalse((self.root/'grade.json').exists())

    def test_interrupted_call_has_no_retry(self):
        self.lock()
        self.transport.side_effect=RuntimeError('stopped')
        with self.assertRaises(RuntimeError):
            self.submit('draft')
        with self.assertRaises(FileNotFoundError):
            self.submit('draft')
        self.assertEqual(self.transport.call_count,1)

    def test_repair_requires_exact_public_replay(self):
        self.lock()
        self.exercise('draft')
        with patch.object(trial,'_measure',return_value={'status':'PASS'}),self.assertRaises(ValueError):
            self.submit('repair')
        self.assertEqual(self.calls,['draft'])

    def test_repair_failure_does_not_trigger_third_attempt(self):
        self.lock()
        self.exercise('draft')
        self.repair='def increment(n): return 42\n'
        self.exercise('repair')
        self.assertEqual(self.finish()['result'],'FAIL')
        with self.assertRaises(ValueError):
            self.submit('repair')
        self.assertEqual(len(self.calls),2)

    def test_lost_receipt_cannot_pass(self):
        self.lock()
        self.transport.side_effect=lambda p,b,r,d:dict(name=r,request=b,state='TIMEOUT',elapsed=280)
        trial.generate(self.p,self.root,'draft')
        report=self.finish()
        self.assertIsNone(report['measured'])
        self.assertEqual(report['result'],'INCONCLUSIVE')

    def test_diagnosis_is_separate(self):
        self.lock()
        self.cause=''
        self.exercise('draft')
        self.exercise('repair')
        g=self.finish()
        self.assertEqual((g['result'],g['diagnosis']),('PASS','MISSING'))

    def test_altered_inspection_blocks_execution(self):
        self.lock()
        trial.review(self.p,self.root,'draft',self.submit('draft'),True,'Approved toy.')
        path=self.root/'draft-review.json'
        path.write_text(json.dumps(dict(read(path),rationale='different')))
        with patch.object(trial,'run_suite') as runner,self.assertRaises(ValueError):
            trial.public(self.p,self.root,'draft',trusted=True)
        runner.assert_not_called()

    def test_scope_drift_does_not_execute_replaced_tests(self):
        self.lock()
        trial.review(self.p,self.root,'draft',self.submit('draft'),True,'Pure toy.')
        original=trial._at
        def swap(*args):
            state=original(*args)
            (self.p/'public/test_inc.py').write_text('# no longer approved')
            return state
        with patch.object(trial,'_at',side_effect=swap), patch.object(trial,'run_suite') as runner:
            with self.assertRaises(ValueError):
                trial.public(self.p,self.root,'draft',trusted=True)
            runner.assert_not_called()

    def test_conditional_template_drift_before_call(self):
        self.lock()
        self.exercise('draft')
        original=fb.request
        def drift(*args,**kwargs):
            pair=original(*args,**kwargs)
            if args[1]=='repair':
                pair[1]['messages'][1]['content']+=' changed'
            return pair
        with patch.object(fb,'request',original):
            self.runtime.side_effect=lambda:setattr(fb,'request',drift)
            with self.assertRaises(ValueError):
                trial.generate(self.p,self.root,'repair')
        self.assertEqual(self.calls,['draft'])
        self.assertFalse((self.root/'repair.reserved').exists())

    def test_public_replays_before_private_grading(self):
        self.lock()
        self.exercise('draft')
        self.exercise('repair')
        trial.close(self.p,self.root)
        def broken(files,cases,**kw):
            self.assertEqual(kw,{'public_details':True})
            if files['inc.py']==RIGHT:
                return {'runner_exit':1}
            return run_suite(files,cases,**kw)
        with patch.object(trial,'run_suite',side_effect=broken),self.assertRaises(ValueError):
            trial.grade(self.p,self.root,trusted=True)
        self.assertFalse((self.root/'grade.json').exists())

    def test_repair_public_replay_uses_frozen_tests(self):
        self.lock()
        self.exercise('draft')
        real=trial._at
        def change(*args):
            result=real(*args)
            (self.p/'public/test_inc.py').write_text('# changed')
            return result
        with patch.object(trial,'_at',side_effect=change),patch.object(trial,'run_suite') as engine:
            with self.assertRaises(ValueError):
                trial.generate(self.p,self.root,'repair')
            engine.assert_not_called()
        self.assertEqual(self.calls,['draft'])

    def test_closure_charge_recomputed_before_grade(self):
        self.lock()
        self.draft=RIGHT
        self.exercise('draft')
        seal=trial.close(self.p,self.root)
        seal['measured']['combined_tokens']=0
        (self.root/'closed.json').write_text(json.dumps(seal))
        (self.root/'closed.seal').write_text(json.dumps(dict(record=digest(seal))))
        with patch.object(trial,'run_suite') as runner,self.assertRaises(ValueError):
            trial.grade(self.p,self.root,trusted=True)
        runner.assert_not_called()

    def test_repair_regression_is_attributed_to_the_suite(self):
        self.draft='def increment(n): return n+1 if n==7 else 1\n'
        self.repair='def increment(n): return 3\n'
        self.lock()
        self.exercise('draft')
        self.exercise('repair')
        report=self.finish()
        self.assertEqual(report['result'],'FAIL')
        self.assertEqual(report['regressions'],['hidden/test_inc.Example.test_n'])
        self.assertEqual(report['restored'],['public/test_inc.Example.test_n'])
