"""Counterfactual inputs and offline paired collection without a server."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from aura import trace67 as t, period_rule67 as calc
from aura.engineering import digest
from tools import clip65, trace67 as run, judge67, judge66
from tests.test_trace66 import HELPERS

GOLD=dict(x=dict(cause='C',block=3,local=1,expected=13,probe=10),
          y=dict(cause='A',block=2,local=0,expected=6,probe=12))


class RuleTests(unittest.TestCase):
    def test_correct_forms(self):
        for formula in ('width*i + local','local+i*width','(i*width)+local+size-size'):
            self.assertTrue(calc.consistent(calc.parse(formula)))

    def test_quadratic_coincidence(self):
        self.assertFalse(calc.consistent(calc.parse('i*width + local*local')))

    def test_conditional_shifts(self):
        for formula in ('i*size+local','i*width+1','width+local','i*width+local-1','0'):
            self.assertFalse(calc.consistent(calc.parse(formula)))

    def test_restricted_arithmetic(self):
        for expr in ('i ** 2','width/size','local%1','width // size','0=1','len(block)','a[0]',
                     'width;0','i.*','local if i else 1','0x1','00','(+1)','0 and 1',
                     'i + \n 1','local+2','-1','size * i * local','0'*97,'i+'*9+'i',
                     None,False,'',' local#','[local]','I'):
            with self.subTest(expr=expr),self.assertRaises(ValueError):
                calc.parse(expr)

    def test_hit_boundaries(self):
        code=calc.parse('width * i + local')
        self.assertEqual(calc.calculate(code,4,3,2,1),13)
        self.assertEqual(calc.calculate(code,4,3,2,-1),-1)
        for coordinates in ((True,1,1,0),(0,2,1,1),(-1,1,1,0),(0,0,1,0),(0,2,2,-2)):
            with self.assertRaises(ValueError):
                calc.calculate(code,*coordinates)

    def test_pinned_prior_helpers(self):
        with self.assertRaises(ValueError):
            t.make_plan(dict(HELPERS,periods=HELPERS['periods']+'\n'))

    def test_wrong_answer_cannot_be_injected(self):
        plan=t.make_plan(HELPERS)
        original=t.decide(plan,'x-tool',dict(cause='C',rule='local+i*width'))
        plan['cases']['x']['trace'][-1]['required']+=2
        changed=t.decide(plan,'x-tool',dict(cause='C',rule='local+i*width'))
        self.assertEqual(changed['answer'],original['answer'])
        self.assertEqual(changed['status'],'FAIL')

    def test_reject_interpolating_both_recordings(self):
        p=t.make_plan(HELPERS)
        for k in GOLD:
            d=t.decide(p,k+'-tool',dict(cause=GOLD[k]['cause'],rule='i*width+local*local'))
            self.assertEqual(d['answer'],GOLD[k])
            self.assertEqual(d['wrong'],['rule'])
            self.assertEqual(d['status'],'FAIL')

    def test_independent_cause_required(self):
        wrong=t.decide(t.make_plan(HELPERS),'y-tool',dict(cause='C',rule='i*width+local'))
        self.assertTrue(wrong['equivalent'])
        self.assertEqual(wrong['wrong'],['cause'])

    def test_exact_decisions(self):
        p=t.make_plan(HELPERS)
        self.assertEqual(digest(p),run.PLAN)
        for lane in t.ORDER:
            gold=GOLD[lane[0]]
            raw=gold if lane.endswith('rows') else dict(cause=gold['cause'],rule='i*width+local')
            decision=t.decide(p,lane,raw)
            self.assertEqual(decision['status'],'PASS')
            self.assertEqual(decision['answer'],gold)

    def test_untrusted_payload_does_not_select_answer(self):
        p=t.make_plan(HELPERS)
        for raw in (dict(cause='A',rule='i*width',probe=12),GOLD['y'],dict(cause='E',rule='0')):
            with self.assertRaises(ValueError):
                t.decide(p,'y-tool',raw)

    def test_both_prompts_show_same_facts(self):
        p=t.make_plan(HELPERS)
        for k in GOLD:
            def facts(lane):
                msg=json.loads(t.payload(p,k+'-'+lane))['messages'][1]['content']
                return msg.split('\nReturn cause')[0]
            self.assertEqual(facts('rows'),facts('tool'))
            self.assertEqual(t.payload(p,k+'-rows',GOLD[k]),t.payload(p,k+'-tool',GOLD[k]))

    def test_repair_cannot_receive_bad_prediction(self):
        with self.assertRaises(ValueError):
            t.payload(t.make_plan(HELPERS),'x-tool',dict(GOLD['x'],probe=0))

    def test_broken_and_correct_control(self):
        p=t.make_plan(HELPERS)
        for k in GOLD:
            self.assertEqual(judge67.recording_tests(p,k,clip65.REFERENCE['clip_positions'])['status'],'PASS')
            self.assertEqual(judge67.recording_tests(p,k,t.broken(k))['status'],'FAIL')


class CallTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'evidence'
        prior=self.home/'prior'
        prior.mkdir(parents=True)
        for k,(name,source) in zip('ab',HELPERS.items()):
            files={name+'.py':source}
            run.write(prior/(k+'.reply'),dict(model=t.CONFIG['model'],message=dict(content=json.dumps(files))))
            receipt=dict(ticket=k,candidate=digest(files),reported_model=t.CONFIG['model'])
            run.write(prior/(k+'-1.json'),receipt)
            run.write(prior/('review-'+k+'.json'),dict(receipt,status='PASS'))
        folder=self.home.parent/'validation/independent'
        folder.mkdir(parents=True)
        (folder/'answers.json').write_text(json.dumps(GOLD,sort_keys=True,indent=2)+'\n')
        run.write(self.home/'plan.json',t.make_plan(HELPERS))
        self.approval=run.permit(self.home)
        self.sent=[]
        for mock in [patch.object(run.providers,'_request',self.mock),patch('tools.match61.check_local'),patch('builtins.print')]:
            mock.start()
            self.addCleanup(mock.stop)

    def mock(self,url,profile,key,body):
        n=len(self.sent)
        self.sent.append(body)
        if n==0:
            raise TimeoutError
        response=[None,dict(cause='C',rule='width*i+local'),
                  dict(cause='A',rule='width*i+local*local'),GOLD['y'],
                  {'clip_positions.py':'fixture'},{'clip_positions.py':'fixture'}][n]
        return json.dumps(dict(model=profile['model'],done=True,done_reason='stop',eval_count=35,
                               prompt_eval_count=544,message=dict(role='assistant',content=json.dumps(response)))).encode()

    def attempt(self):
        run.collect(self.home,approval=self.approval)

    def test_missing_approval(self):
        with self.assertRaises(ValueError):
            run.collect(self.home,approval=True)
        self.assertEqual(self.sent,[])

    def test_replay_and_gates(self):
        self.attempt()
        outcomes=judge66.ledger(self.home,self.approval,collector=run,order=t.ORDER)
        self.assertEqual(set(outcomes['repairs']),{'x-tool','y-rows'})
        self.assertEqual(outcomes['diagnoses']['x-rows']['status'],'TIMEOUT')
        self.assertEqual(outcomes['diagnoses']['y-tool']['wrong'],['rule'])
        self.assertEqual(len(self.sent),6)

    def test_no_repeats(self):
        self.attempt()
        with self.assertRaises(ValueError):
            self.attempt()
        with self.assertRaises(ValueError):
            run.posted(self.home,'x-rows','diagnosis')
        self.assertEqual(len(self.sent),6)

    def test_unearned_repair_rejected(self):
        self.attempt()
        with self.assertRaises(ValueError):
            run.posted(self.home,'y-tool','repair',GOLD['y'])
        self.assertEqual(len(self.sent),6)

    def test_reject_changed_reply(self):
        self.attempt()
        reply=run.panel(self.home,'x-tool','diagnosis')[1]
        reply.write_bytes(reply.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            run.diagnose(self.home,'x-tool')

    def test_reject_changed_oracle(self):
        (self.home.parent/'validation/independent/answers.json').write_text('{}')
        with self.assertRaises(ValueError):
            self.attempt()
        self.assertEqual(self.sent,[])
