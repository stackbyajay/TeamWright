"""Offline controls for engineering decisions and journal integrity."""
from hashlib import sha256
import json
import unittest
from aura.engineering import digest
from aura.ollama_stream import SOURCE_FORMAT, validate_answer
from aura.qualification import clearing, choose, grade, inspect_result

ANSWER = dict(line=4, cause='Independent explanation.', actual=[2,1],
              expected=[2,2], distinguishes='B')
ORACLE = {**ANSWER, 'rival':[2,0]}
BODY = json.dumps(dict(model='fixture:local', stream=True, messages=[],
                       options=dict(num_predict=80,num_ctx=4096))).encode()
SUCCESS = dict(tests=3, original_passes=2, original_failures=1, candidate_passes=3,
               candidate_failures=0, fixed=1, remaining=0, regressions=0, exceptions=0,
               wrong_types=0, mutations=0, status='PASS')


def readings(answer):
    return [dict(case='sample',reader=r,answer=digest(answer),mechanism=True,accurate=True,
                 no_fix=True,why='Reason verified.') for r in ('one','two')]


def sample():
    text=json.dumps(ANSWER)
    meter={'prompt':60,'generated':36,'cached':0}
    job=dict(status='COMPLETED',sha256=sha256(BODY).hexdigest(),dispatched=True,
             count=2,cursor=2,first_answer=2.,start=1.,end=3.1,last_frame=3.,
             draft=text,answer=ANSWER.copy(),usage=meter,reason='stop')
    frames=[dict(seq=1,at=2.,frame=dict(content=text,done=False,thought=False,usage=None,reason=None)),
            dict(seq=2,at=3.,frame=dict(content='',done=True,thought=False,usage=meter,reason='stop'))]
    return job,frames


class Diagnosis(unittest.TestCase):
    def test_one_correct_case_enters_selection(self):
        row=grade('sample',ANSWER,ORACLE,readings(ANSWER))
        self.assertEqual(choose({'sample':row},['sample']),'sample')

    def test_numeric_errors_block_even_with_review(self):
        for field,bad in [('line',0),('line',3),('expected',[1,2]),('actual',[3,1]),('distinguishes','A')]:
            wrong={**ANSWER,field:bad}
            row=grade('sample',wrong,ORACLE,readings(wrong))
            self.assertEqual(row['status'],'FAIL')
            self.assertIsNone(choose({'sample':row},['sample']))

    def test_true_does_not_mean_one(self):
        wrong=dict(ANSWER,actual=[2,True])
        with self.assertRaises(ValueError):
            grade('sample',wrong,ORACLE,readings(wrong))

    def test_old_review_cannot_cover_rephrased_answer(self):
        with self.assertRaises(ValueError):
            grade('sample',dict(ANSWER,cause='different'),ORACLE,readings(ANSWER))

    def test_both_reviewers_must_agree_on_all_criteria(self):
        for k in ('mechanism','accurate','no_fix'):
            readers=readings(ANSWER)
            readers[1][k]=False
            self.assertFalse(grade('sample',ANSWER,ORACLE,readers)['eligible'])

    def test_same_reviewer_cannot_approve_twice(self):
        readers=readings(ANSWER)
        readers[1]['reader']=' ONE '
        with self.assertRaises(ValueError):
            grade('sample',ANSWER,ORACLE,readers)

    def test_ambiguous_rival_rejected(self):
        with self.assertRaises(ValueError):
            grade('sample',ANSWER,dict(ORACLE,rival=[0,0]),readings(ANSWER))

    def test_incomplete_and_unavailable(self):
        row=grade('sample',None,ORACLE,[])
        self.assertEqual(row['status'],'UNGRADABLE')
        self.assertIsNone(choose({'sample':row},['sample']))
        with self.assertRaises(ValueError):
            choose({'sample':row},['sample','missing'])
        with self.assertRaises(ValueError):
            choose({'sample':dict(row,eligible=True)},['sample'])


class Evidence(unittest.TestCase):
    def test_round_trip(self):
        self.assertEqual(inspect_result(BODY,*sample()),ANSWER)

    def test_inconsistent_record(self):
        for k,v in [('draft','bad'),('cursor',1),('count',1),('sha256','a'),('first_answer',1.5),
                    ('end',1.),('dispatched',False),('answer',dict(ANSWER,line=3)),('reason','length')]:
            job,frames=sample()
            job[k]=v
            with self.subTest(k=k), self.assertRaises(ValueError):
                inspect_result(BODY,job,frames)

    def test_bad_frame(self):
        for k,v in [('seq',0),('at',0)]:
            job,frames=sample()
            frames[1][k]=v
            with self.assertRaises(ValueError):
                inspect_result(BODY,job,frames)

    def test_late_stream_rejected(self):
        for a,b in ((92.,93.),(2.,33.)):
            job,frames=sample()
            frames[0]['at'],frames[1]['at']=a,b
            job.update(first_answer=a,last_frame=b,end=b+.1)
            with self.assertRaises(ValueError):
                inspect_result(BODY,job,frames)

    def test_inflated_credits(self):
        job,frames=sample()
        job['usage']['cached']=61
        with self.assertRaises(ValueError):
            inspect_result(BODY,job,frames)

    def test_unknown_status_fails_closed(self):
        job,frames=sample()
        del job['answer']
        job['status']='UNSUPPORTED'
        with self.assertRaises(ValueError):
            inspect_result(BODY,job,frames)

    def test_timeout_never_upgrades_to_correct(self):
        job,frames=sample()
        job['status']='TOTAL_DEADLINE'
        with self.assertRaises(ValueError):
            inspect_result(BODY,job,frames)
        del job['answer']
        self.assertIsNone(inspect_result(BODY,job,frames))

    def test_source_envelope_is_opt_in(self):
        body=json.dumps({**json.loads(BODY),'format':SOURCE_FORMAT}).encode()
        source=json.dumps({'source':'def foo(n): return n'})
        self.assertTrue(validate_answer(body,source)['source'])
        for b,t in ((BODY,source),(body,json.dumps(ANSWER)),(body,'{"source":""}'),
                    (body,'{"source":"code","other":true}')):
            with self.assertRaises(ValueError):
                validate_answer(b,t)


class Repair(unittest.TestCase):
    def test_real_improvement(self):
        self.assertTrue(clearing(SUCCESS))

    def test_incomplete_repair_fails(self):
        row=dict(SUCCESS,status='FAIL',remaining=1,fixed=0,candidate_passes=2,candidate_failures=1)
        self.assertFalse(clearing(row))

    def test_fix_and_regression_fails(self):
        row=dict(SUCCESS,status='FAIL',regressions=1,candidate_passes=2,candidate_failures=1)
        self.assertFalse(clearing(row))

    def test_inconsistent_green_rejected(self):
        for k,v in [('fixed',0),('tests',4),('exceptions',1),('candidate_passes',True),
                    ('regressions',1),('original_failures',0)]:
            with self.assertRaises(ValueError):
                clearing({**SUCCESS,k:v})


class AdvisoryHistory(unittest.TestCase):
    def setUp(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        self.path=Path(self.enterContext(TemporaryDirectory()))/'capabilities.sqlite'
        self.model=dict(model='local',model_sha256='a'*64,ollama='local',quantization='fixture',
                        threads=4,think=None,max_tokens=96,context=4096)
        self.obs=dict(case='probe',request='b'*64,status='UNGRADABLE',complete=False,
                      seconds=420.1,generated=None,prompt=None,evidence='c'*64)

    def save(self, **changes):
        from aura.qualification import record_panel
        return record_panel(self.path,self.model,dict(probe={**self.obs,**changes}))

    def test_preserves_timeout_and_refuses_new_credit(self):
        from aura.registry import report
        self.assertEqual('ADDED',self.save())
        self.assertEqual('UNCHANGED',self.save())
        with self.assertRaises(ValueError):
            self.save(status='PASS',complete=True,prompt=42,generated=12)
        data=report(self.path)
        self.assertEqual(data['records'],1)
        self.assertEqual(data['authority'],'ADVISORY_ONLY')
        self.assertEqual(data['runs'][0]['observations'][0]['passed'],0)

    def test_no_completion_without_usage(self):
        with self.assertRaises(ValueError):
            self.save(status='PASS',complete=True)

    def test_refuses_bad_identifier(self):
        with self.assertRaises(ValueError):
            self.save(request='wrong')

    def test_preserves_grading_separately_from_coverage(self):
        from aura.registry import report
        self.save(status='FAIL',complete=True,prompt=61,generated=21)
        entry=report(self.path)['runs'][0]['observations'][0]
        self.assertEqual((entry['completed'],entry['passed'],entry['guidance']),(1,0,'HOLD'))
