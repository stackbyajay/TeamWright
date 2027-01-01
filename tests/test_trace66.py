"""All transports in these regression tests are synthetic and isolated."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from aura import trace66 as t, position_checks
from aura.engineering import digest
from tools import trace66 as run, judge66, clip65



HELPERS = {'first_clip': 'def first_clip(block, limit):\n    for i, sample in enumerate(block):\n        if abs(sample) >= limit:\n            return i\n    return -1\n', 'periods': 'def periods(samples, width):\n    if not samples:\n        return []\n    result = []\n    current_period = []\n    for sample in samples:\n        current_period.append(sample)\n        if len(current_period) == width:\n            result.append(current_period)\n            current_period = []\n    if current_period:\n        result.append(current_period)\n    return result\n'}
EXPECTED = {'p': {'block': 2, 'cause': 'D', 'expected': 9, 'local': 1, 'probe': 8}, 'q': {'block': 1, 'cause': 'B', 'expected': 8, 'local': 3, 'probe': 9}}


class TestFacts(unittest.TestCase):
    def setUp(self):
        self.p=t.make_plan(HELPERS)

    def test_frozen_cases(self):
        self.assertEqual(digest(self.p),run.PLAN)
        for key,case in self.p['cases'].items():
            self.assertEqual(t.truth(key,case),EXPECTED[key])
            wrong=[r for r in case['trace'] if r['required']!=r['observed']]
            self.assertEqual(len(wrong),2)
            self.assertEqual(wrong[0]['block'],EXPECTED[key]['block'])

    def test_change_helper(self):
        with self.assertRaises(ValueError):
            t.make_plan(dict(HELPERS,periods=HELPERS['periods']+'\n'))

    def test_same_facts(self):
        for key,case in self.p['cases'].items():
            samples=case['trace']
            cols=json.loads(t.render(samples,'columns'))
            self.assertEqual([{k:c[i] for k,c in cols.items()} for i in range(len(samples))],
                             json.loads(t.render(samples,'rows')))
            requests=[]
            for style in ['columns','rows']:
                wire=json.loads(t.payload(self.p,key+'-'+style))
                msg=wire['messages'][1]
                msg['content']=msg['content'].replace(t.render(samples,style),'TRACE')
                self.assertEqual(msg['content'].count('TRACE'),1)
                requests.append(wire)
            self.assertEqual(*requests)

    def test_wrong_fields(self):
        for key,answer in EXPECTED.items():
            for field,val in answer.items():
                bad=dict(answer,**{field:'A' if field=='cause' else val+1})
                v=t.grade(key,self.p['cases'][key],bad)
                self.assertEqual(v['wrong'],[field])
                with self.assertRaises(ValueError):
                    t.payload(self.p,key+'-rows',bad)

    def test_probe_boundaries(self):
        case=self.p['cases']['p']
        for x,expected in [(9,'PROBE_OUTSIDE_RECORDING'),(0,'PROBE_OUTSIDE_FINAL_PERIOD'),
                           (7,'PROBE_NOT_CLIPPED')]:
            self.assertIn(expected,position_checks.explain(case,dict(EXPECTED['p'],probe=x)))
        self.assertEqual(position_checks.explain(case,EXPECTED['p']),[])
        earlier=dict(case,probe=[[2,1,3,-9,8],3,7])
        self.assertIn('EARLIER_CLIP_IN_FINAL_PERIOD',
                      position_checks.explain(earlier,dict(EXPECTED['p'],probe=4)))

    def test_wrong_cause_cannot_pass_on_arithmetic_alone(self):
        case=self.p['cases']['q']
        wrong=dict(EXPECTED['q'],cause='A')
        self.assertEqual(position_checks.explain(case,wrong),[])
        self.assertEqual(t.grade('q',case,wrong)['status'],'FAIL')

    def test_first_mismatch(self):
        case=self.p['cases']['p']
        later=dict(EXPECTED['p'],block=3,local=0,expected=12)
        self.assertEqual(position_checks.explain(case,later),['EARLIER_MISMATCH'])

    def test_type_traps(self):
        for value in [False,1.0,'1',None,-1,2**64]:
            with self.assertRaises(ValueError):
                t.grade('q',self.p['cases']['q'],dict(EXPECTED['q'],block=value))

    def test_repair_context_is_neutral(self):
        for key in EXPECTED:
            wire=[t.payload(self.p,key+'-'+style,EXPECTED[key]) for style in ('rows','columns')]
            self.assertEqual(*wire)
            self.assertNotIn(b'Measured trace',wire[0])

    def test_independent_integration_controls(self):
        source=clip65.REFERENCE['clip_positions']
        good=judge66.integration(self.p,'p',EXPECTED['p'],source)
        self.assertEqual(good['period_usage']['status'],'PASS')
        self.assertEqual(good['passed'],15)
        bad=judge66.integration(self.p,'q',EXPECTED['q'],self.p['cases']['q']['broken'])
        self.assertNotEqual(bad['status'],'PASS')

    def test_late_dependency_recomputation(self):
        from aura import clip_usage65
        src=clip65.REFERENCE['clip_positions'].replace('local = first_clip(block, limit)',
            'local = first_clip(block, limit)\n'
            '        if i >= 5: local = next((k for k,v in enumerate(block) if abs(v)>=limit),-1)')
        bad=clip_usage65.check(dict(HELPERS,clip_positions=src))
        self.assertEqual(bad,dict(status='FAIL',reason='CLIP_NOT_USED'))

    def test_prior_inspection_required(self):
        for value in [{'clip_positions.py':'def x(): pass'}, {}, {'x':'value'}]:
            with self.assertRaises(ValueError):
                judge66.reviewed_program(value,'0'*64)


class TestCalls(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'evidence'
        prior=self.home/'prior'
        prior.mkdir(parents=True)
        for stage,(name,body) in zip('ab',HELPERS.items()):
            files={name+'.py':body}
            run.write(prior/(stage+'.reply'),dict(model=t.CONFIG['model'],message=dict(content=json.dumps(files))))
            receipt=dict(ticket=stage,candidate=digest(files),reported_model=t.CONFIG['model'])
            run.write(prior/(stage+'-1.json'),receipt)
            run.write(prior/('review-'+stage+'.json'),dict(receipt,status='PASS'))
        folder=self.home.parent/'validation/independent'
        folder.mkdir(parents=True)
        (folder/'answers.json').write_text(json.dumps(EXPECTED,sort_keys=True,indent=2)+'\n')
        run.write(self.home/'plan.json',run.plan_from_prior(self.home))
        self.calls=[]
        transport=patch.object(run.providers,'_request',self.mock)
        health=patch('tools.match61.check_local')
        quiet=patch('builtins.print')
        for mock in (transport,health,quiet):
            mock.start()
            self.addCleanup(mock.stop)
        self.approval=run.permit(self.home)

    def mock(self,url,profile,key,body):
        self.calls.append(json.loads(body))
        i=len(self.calls)
        if i==1:
            raise TimeoutError
        if i==2:
            answer=EXPECTED['p']
        elif i<=4:
            answer=dict(EXPECTED['q'],probe=10)
        else:
            answer={'clip_positions.py':clip65.REFERENCE['clip_positions']}
        return json.dumps(dict(model=t.CONFIG['model'],done=True,done_reason='stop',
                               prompt_eval_count=600,eval_count=512 if i==3 else 51,
                               message=dict(role='assistant',content=json.dumps(answer)))).encode()

    def run_once(self):
        run.collect(self.home,approval=self.approval)

    def test_missing_approval(self):
        with self.assertRaises(ValueError):
            run.collect(self.home,approval='yes')
        self.assertEqual(self.calls,[])

    def test_timeout_does_not_consume_other_work(self):
        self.run_once()
        result=judge66.ledger(self.home,self.approval)
        self.assertEqual(len(self.calls),5)
        self.assertEqual(set(result['repairs']),{'p-rows'})
        self.assertEqual(result['diagnoses']['p-columns']['status'],'TIMEOUT')
        self.assertTrue(result['calls'][2]['at_token_ceiling'])

    def test_no_resend(self):
        self.run_once()
        with self.assertRaises(ValueError):
            self.run_once()
        with self.assertRaises((ValueError,FileExistsError)):
            run.posted(self.home,'p-columns','diagnosis')
        self.assertEqual(len(self.calls),5)

    def test_cannot_release_on_private_miss(self):
        self.run_once()
        with self.assertRaises(ValueError):
            run.posted(self.home,'q-rows','repair',EXPECTED['q'])
        self.assertEqual(len(self.calls),5)

    def test_frozen_plan(self):
        path=self.home/'plan.json'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            self.run_once()
        self.assertFalse(self.calls)

    def test_changed_answer(self):
        path=self.home.parent/'validation/independent/answers.json'
        path.write_text('{}')
        with self.assertRaises(ValueError):
            self.run_once()
        self.assertFalse(self.calls)

    def test_journal_mutation(self):
        self.run_once()
        path=run.panel(self.home,'p-rows','diagnosis')[1]
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError):
            judge66.ledger(self.home,self.approval)

    def test_truncated_conflicts_never_qualify(self):
        row=dict(model=t.CONFIG['model'],done=True,done_reason='stop',eval_count=28,prompt_eval_count=529)
        for flag in (True,1,'false',None):
            for key in ({'truncated':flag},{'message':{'truncated':flag}}):
                self.assertEqual(run.reply_status(dict(row,**key)),'INVALID_RESPONSE')
        self.assertEqual(run.reply_status(dict(row,truncated=False)),'OK')

    def test_limits_and_identity(self):
        record=dict(model=t.CONFIG['model'],done=True,done_reason='stop',eval_count=30,prompt_eval_count=415)
        self.assertEqual(run.reply_status(record),'OK')
        for change in [dict(model='wrong'),dict(remote_host='x'),dict(eval_count=513),
                       dict(eval_count=True),dict(done_reason='length'),dict(prompt_eval_count=3950)]:
            self.assertNotEqual(run.reply_status(dict(record,**change)),'OK')
