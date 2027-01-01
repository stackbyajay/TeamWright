"""Offline checks for the shared diagnosis and the two repair edit scopes."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import handoff68 as t
from aura.engineering import digest
from tools import handoff68 as run, judge68, clip65
from tests.test_trace66 import HELPERS

GOLD = dict(m=dict(cause='C',block=2,local=3,expected=13,probe=14),
            n=dict(cause='B',block=2,local=0,expected=8,probe=10))
RULE = 'i * width + local'
RECEIPT = dict(request='1'*64, reply='2'*64, meter='3'*64)


class Transfer(unittest.TestCase):
    def setUp(self):
        self.p = t.make_plan(HELPERS)
        self.d = t.decide(self.p, 'm', dict(cause='double_local', rule=RULE))
        self.h = t.transfer(self.p, 'm', self.d, RECEIPT)

    def test_distinct_shuffled_causes(self):
        self.assertNotEqual(*[c['options'] for c in self.p['cases'].values()])
        for k,c in self.p['cases'].items():
            self.assertEqual(t.truth(k,c), GOLD[k])
            fmt = json.loads(t.payload(self.p,k))['format']
            self.assertEqual(fmt['properties']['cause']['enum'], c['options'])

    def test_correct_positions_wrong_cause(self):
        d=t.decide(self.p,'m',dict(cause='omit_start',rule=RULE))
        self.assertEqual(d['wrong'],['cause'])
        with self.assertRaises(ValueError):
            t.transfer(self.p,'m',d,RECEIPT)

    def test_formula_matching_only_one_trace_rejected(self):
        d=t.decide(self.p,'n',dict(cause='omit_start',rule='width*i+local+i*local'))
        self.assertEqual(d['answer'],GOLD['n'])
        self.assertEqual(d['wrong'],['rule'])

    def test_no_cause_or_patch_injection(self):
        for raw in [dict(cause='C',rule=RULE),dict(cause='double_local',rule=RULE,extra=1),
                    dict(cause='double_local',rule='i*width+local # text')]:
            with self.assertRaises(ValueError):
                t.decide(self.p,'m',raw)

    def test_cannot_grant_own_transfer(self):
        self.d['answer']['block'] = 0
        with self.assertRaises(ValueError):
            t.transfer(self.p,'m',self.d,RECEIPT)

    def test_case_binding(self):
        with self.assertRaises(ValueError):
            t.payload(self.p,'n-free',self.h)

    def test_changed_handoff_fields(self):
        for name,value in [('version','0'),('plan','stale'),('destinations',['m-slot']),
                           ('diagnosis',GOLD['n']),('boundary',dict(clean=0)),('receipt',{})]:
            with self.subTest(name=name),self.assertRaises(ValueError):
                t.payload(self.p,'m-free',dict(self.h,**{name:value}))

    def test_equal_inputs_and_limits(self):
        slot,free=[json.loads(t.payload(self.p,'m-'+arm,self.h)) for arm in ('slot','free')]
        for k in ['model','stream','options']:
            self.assertEqual(slot[k],free[k])
        self.assertEqual(slot['options'],dict(temperature=0,num_predict=512))
        texts=[v['messages'][1]['content'].rsplit('\n',1)[0] for v in [slot,free]]
        self.assertEqual(*texts)
        self.assertIn(RULE,texts[0])
        self.assertIn('hit of 0 is valid',texts[0])
        self.assertIn('Keep -1 unchanged',texts[0])
        self.assertNotIn(RECEIPT['reply'],texts[0])

    def test_slot_cannot_rewrite_or_change_equivalent_operand_order(self):
        for submission in [dict(rule='local+width*i'),dict(rule='0'),dict(rule=RULE,extra='pass'),
                           {'clip_positions.py':'pass'}]:
            with self.assertRaises(ValueError):
                t.materialize(self.p,'m-slot',self.h,submission)

    def test_only_live_slot_changes(self):
        code=t.materialize(self.p,'m-slot',self.h,dict(rule='i*width+local'))
        self.assertEqual(code,t.broken('m').replace(t.BUG['m'],'(i*width+local)'))

    def test_size_alias_preserves_grouping(self):
        rule='i*size+i*(width-size)+local'
        d=t.decide(self.p,'n',dict(cause='omit_start',rule=rule))
        h=t.transfer(self.p,'n',d,RECEIPT)
        code=t.materialize(self.p,'n-slot',h,dict(rule=rule))
        self.assertIn('else (i*len(block)+i*(width-len(block))+local)', code)

    def test_free_source_stays_unmodified(self):
        raw={'clip_positions.py':'def wrong(): pass\n'}
        self.assertEqual(t.materialize(self.p,'m-free',self.h,raw),raw['clip_positions.py'])
        with self.assertRaises(ValueError):
            t.materialize(self.p,'m-free',self.h,dict(rule=RULE))


class CallTests(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'evidence'
        prior=self.home/'prior'
        prior.mkdir(parents=True)
        for k,(name,source) in zip('ab',HELPERS.items()):
            files={name+'.py':source}
            run.write(prior/(k+'.reply'),dict(model=t.trace66.CONFIG['model'],message=dict(content=json.dumps(files))))
            receipt=dict(ticket=k,candidate=digest(files),reported_model=t.trace66.CONFIG['model'])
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
        if getattr(self,'timeout',False) and n==0:
            raise TimeoutError
        schema=json.loads(body)['format']['required']
        response=dict(rule=RULE)
        if 'cause' in schema:
            response['cause']=['double_local','omit_start'][n]
            if n==0 and getattr(self,'wrong',False):
                response['cause']='double_start'
        if schema==['clip_positions.py']:
            response={'clip_positions.py':clip65.REFERENCE['clip_positions']}
        reason='length' if getattr(self,'ceiling',False) and n==0 else 'stop'
        return json.dumps(dict(model=profile['model'],done=True,done_reason=reason,
                               eval_count=512 if reason=='length' else 35,prompt_eval_count=544,
                               message=dict(role='assistant',content=json.dumps(response)))).encode()

    def attempt(self):
        run.collect(self.home,approval=self.approval)
        return judge68.ledger(self.home,self.approval)

    def test_correct_calls(self):
        outcomes=self.attempt()
        self.assertEqual([c['lane'] for c in outcomes['calls']],list(t.CASES+t.ORDER))
        self.assertEqual(len(self.sent),6)
        for case in 'mn':
            self.assertEqual(*[outcomes['repairs'][case+'-'+arm]['handoff'] for arm in ('slot','free')])

    def test_no_retries(self):
        self.attempt()
        with self.assertRaises(ValueError):
            self.attempt()
        with self.assertRaises(ValueError):
            run.posted(self.home,'m','diagnosis')
        self.assertEqual(len(self.sent),6)

    def test_wrong_cause_blocks_both(self):
        self.wrong=True
        result=self.attempt()
        self.assertEqual(result['diagnoses']['m']['wrong'],['cause'])
        self.assertEqual(set(result['repairs']),{'n-free','n-slot'})

    def test_timeout_continues(self):
        self.timeout=True
        outcomes=self.attempt()
        self.assertEqual(outcomes['diagnoses']['m']['status'],'TIMEOUT')
        self.assertEqual(len(self.sent),4)

    def test_budget_continues(self):
        self.ceiling=True
        outcomes=self.attempt()
        self.assertEqual(outcomes['diagnoses']['m']['status'],'LIMIT_REACHED')
        self.assertEqual(len(self.sent),4)

    def test_changed_approval(self):
        with self.assertRaises(ValueError):
            run.collect(self.home,approval='no')
        self.assertFalse(self.sent)

    def test_replaced_oracle(self):
        (self.home.parent/'validation/independent/answers.json').write_text('{}')
        with self.assertRaises(ValueError):
            self.attempt()
        self.assertFalse(self.sent)

    def test_replaced_receipt(self):
        self.attempt()
        path=self.home/'handoffs.json'
        original=run.read(path)
        for field in ('meter','reply','request'):
            doc=deepcopy(original)
            doc['m']['receipt'][field]='f'*64
            path.write_text(json.dumps(doc))
            with self.assertRaises(ValueError):
                run.verified(self.home)

    def test_equivalent_rewrite_of_verified_proposal(self):
        self.attempt()
        path=self.home/'handoffs.json'
        doc=run.read(path)
        doc['n']['rule']='width*i+local'
        path.write_text(json.dumps(doc))
        with self.assertRaises(ValueError):
            run.verified(self.home)

    def test_rebind_at_release(self):
        original=run.posted
        def altered(home,lane,stage):
            if stage=='repair':
                path=home/'handoffs.json'
                doc=run.read(path)
                doc['m']['receipt']['reply']='a'*64
                path.write_text(json.dumps(doc))
            original(home,lane,stage)
        with patch.object(run,'posted',altered),self.assertRaises(ValueError):
            self.attempt()
        self.assertEqual(len(self.sent),2)

    def test_unexpected_record(self):
        self.attempt()
        (self.home/'calls/extra').write_bytes(b'')
        with self.assertRaises(ValueError):
            judge68.ledger(self.home,self.approval)

    def test_changed_file_blocks_all_execution(self):
        self.attempt()
        pins=judge68.prepare(self.home,self.approval)
        run.write(self.home/'inspection.json',dict(pins=pins,approval=self.approval,
                  closed_sha256=run.sha(self.home/'closed.json')))
        (self.home/'candidates/n-slot.py').write_bytes(b'wrong')
        with patch.object(judge68.judge66,'integrate_pcm') as check,self.assertRaises(ValueError):
            judge68.audit(self.home)
        check.assert_not_called()

    def test_inspection_rejection(self):
        self.attempt()
        pins=judge68.prepare(self.home,self.approval)
        run.write(self.home/'inspection.json',dict(pins=dict.fromkeys(pins),approval=self.approval,
                  closed_sha256=run.sha(self.home/'closed.json')))
        report=judge68.audit(self.home)
        self.assertTrue(all(x['status']=='INSPECTION_FAILED' for x in report['repairs'].values()))


class CauseChecks(unittest.TestCase):
    def test_unseen_causes(self):
        from aura.cause68 import discriminate
        for want,trace in [('double_start',[2,-1,16,25]),('double_local',[4,-1,8,14]),
                           ('omit_start',[2,-1,0,1]),('subtract_local',[-2,-1,8,11])]:
            self.assertEqual(discriminate(4,[2,-1,0,1],trace)['cause'],want)

    def test_indistinguishable_evidence(self):
        from aura.cause68 import discriminate
        self.assertEqual(discriminate(4,[-1,0],[ -1,4])['status'],'NO_FAILURE')
        self.assertEqual(discriminate(4,[0,1],[0,77])['status'],'UNKNOWN')
        self.assertEqual(discriminate(4,[-1,0],[3,4])['status'],'UNKNOWN')
        self.assertEqual(discriminate(4,[-1,2],[-1,2])['status'],'AMBIGUOUS')

    def test_malformed_measurement(self):
        from aura.cause68 import discriminate
        for args in [(True,[],[]),(0,[],[]),(1,[0],[]),(4,[False],[0]),(1,[1],[1]),
                     (1,[0],[False]),(4,[-2],[0])]:
            with self.assertRaises(ValueError):
                discriminate(*args)

    def test_retrospective_uses_no_expected_column(self):
        from aura.cause68 import explain
        plan=t.make_plan(HELPERS)
        for k,claim in [('m','double_start'),('n','subtract_local')]:
            case=deepcopy(plan['cases'][k])
            for r in case['trace']:
                del r['required']
            review=explain(case,claim)
            self.assertEqual(review['cause'],t.CAUSE[k])
            self.assertIsNotNone(review['counterexample'])
            self.assertFalse(review['model_credit'])


class LongDependencyCheck(unittest.TestCase):
    def test_recomputed_late_hit_rejected(self):
        from aura.clip_usage65 import check
        correct=clip65.REFERENCE['clip_positions']
        self.assertEqual(check(dict(HELPERS,clip_positions=correct))['status'],'PASS')
        for start in (15, 31):
            changed=correct.replace('local = first_clip(block, limit)',
                'local = first_clip(block, limit)\n        if i >= %d:\n'
                '            local = next((j for j,x in enumerate(block) if abs(x) >= limit), -1)' % start)
            self.assertNotEqual(changed, correct)
            self.assertEqual(check(dict(HELPERS,clip_positions=changed)),
                             dict(status='FAIL',reason='CLIP_NOT_USED'))
