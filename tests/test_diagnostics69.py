"""No live models. Exercise measurement-driven routing, approvals and the paired gate."""
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from aura import catalog69 as registry, diagnostics69 as d, repair69 as goal, toolcheck69 as checker
from aura.engineering import digest
from tools import repair69 as run, judge69, clip65
from tests.test_trace66 import HELPERS


def sample(width, a=1, b=1, c=1):
    hits=[0,2,-1,1,0]
    return d.observations(width,hits,[-1 if j<0 else a*width*i+b*j+c for i,j in enumerate(hits)])


def approve(proposal, learn, hold):
    return checker.validate(proposal, [learn], hold, author='synthesizer',reviewer='independent-B')


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.trace=sample(4)
        self.held=sample(5)
        self.program=d.program(1,1,1)
        self.receipt=approve(self.program,self.trace,self.held)
        self.catalog=checker.ToolLibrary([digest(self.receipt)])

    def test_existing_tool(self):
        for a,b,name in [(2,1,'double_start'),(1,2,'double_local'),
                         (0,1,'omit_start'),(1,-1,'subtract_local')]:
            result=d.select(sample(4,a,b,0),followup=lambda:self.fail('redundant measurement'))
            self.assertEqual((result['tool'],result['origin']),(name,'built-in'))

    def test_healthy_stops(self):
        self.assertEqual(d.select(sample(4,1,1,0))['status'],'NO_FAILURE')
        self.assertEqual(d.select(d.observations(1,[],[]))['status'],'NO_FAILURE')

    def test_forbid_answers_or_invalid_types(self):
        for bad in [dict(self.trace,answer=3),dict(self.trace,width=True),
                    dict(self.trace,hits=[1]),dict(self.trace,hits=[0,1,-1,True,1]),
                    dict(self.trace,hits=[0,1,-1,4,1]),dict(self.trace,actual=[1]*4097)]:
            with self.assertRaises(ValueError): d.select(bad)

    def test_catalog_hit_alone_can_be_inconclusive(self):
        # Doubled local offset and a plus-one fault both return 2.
        sparse=d.observations(4,[1],[2])
        self.assertEqual(d.select(sparse)['status'],'AMBIGUOUS')
        obtain=Mock(return_value=self.trace)
        routed=d.select(sparse,followup=obtain)
        obtain.assert_called_once()
        self.assertEqual(routed['status'],'PROPOSED')
        self.assertEqual(routed['steps'],['compare','measure','compare','synthesize'])
        self.assertEqual(routed['proposal'],self.program)

    def test_resolve_ambiguous_builtin(self):
        first=d.observations(2,[0,1],[0,1])
        self.assertEqual(d.select(first)['status'],'AMBIGUOUS')
        self.assertEqual(d.select(first,followup=lambda:sample(4,0,1,0))['tool'],'omit_start')

    def test_duplicate_evidence(self):
        sparse=d.observations(4,[1],[2])
        with self.assertRaises(ValueError): d.select(sparse,followup=lambda:sparse)

    def test_limit_and_bounded_work(self):
        for n in [0,1,2,3]:
            result=d.select(d.observations(4,[1],[2]),followup=lambda:self.trace,budget=n)
            self.assertEqual(result['status'],'LIMIT')
            self.assertLessEqual(len(result['steps']),n)
        for n in [True,-1,5]:
            with self.assertRaises(ValueError): d.select(self.trace,budget=n)

    def test_contradiction_does_not_create_tool(self):
        bad=sample(4)
        bad['actual'][2]=1
        self.assertEqual(d.select(bad)['status'],'UNKNOWN')
        self.assertEqual(d.select(sample(4,7,1,0))['status'],'UNKNOWN')

    def test_discovery_without_registration(self):
        out=d.select(self.trace,catalog=self.catalog)
        self.assertEqual(out['status'],'PROPOSED')
        self.assertEqual(out['proposal'],self.program)
        self.assertFalse(self.catalog.programs())

    def test_distinct_reviewer(self):
        for reviewer in ['A',' a ','',None]:
            with self.assertRaises(ValueError):
                checker.validate(self.program,[self.trace],self.held,author='a',reviewer=reviewer)

    def test_weak_holdout(self):
        for held in [self.trace, d.observations(7,[-1,0,0,0],[-1,8,15,22]),
                     d.observations(8,[0,1,2],[1,10,19]),sample(8,1,1,2)]:
            with self.assertRaises(ValueError): approve(self.program,self.trace,held)

    def test_clean_sentinel_and_different_measurement(self):
        for n in [0,2,4]:
            bad=deepcopy(self.held)
            bad['actual'][n]+=1
            with self.assertRaises(ValueError): approve(self.program,self.trace,bad)

    def test_only_bounded_data(self):
        for change in [dict(clean=0),dict(weights=[True,1,1]),dict(extra='pass'),
                       dict(weights=[4,0,1]),dict(weights=[0,'i',0])]:
            with self.assertRaises(ValueError): d.predict(dict(self.program,**change),self.trace)

    def test_modified_certificate(self):
        bad=deepcopy(self.receipt)
        bad['tool']['weights'][0]=2
        with self.assertRaises(ValueError): self.catalog.register(bad)
        with self.assertRaises(ValueError): checker.ToolLibrary([digest(bad)]).register(bad)

    def test_selection_after_approval(self):
        name=self.catalog.register(self.receipt)
        self.receipt['tool']['weights'][0]=2
        found=d.select(sample(13),catalog=self.catalog)
        self.assertEqual((found['tool'],found['origin']),(name,'registry'))
        self.assertEqual(d.select(sample(13,1,1,-1),catalog=self.catalog)['status'],'PROPOSED')

    def test_duplicate_entry(self):
        self.catalog.register(self.receipt)
        with self.assertRaises(ValueError): self.catalog.register(self.receipt)

    def test_recheck_internal_record(self):
        key=self.catalog.register(self.receipt)
        self.catalog._entries[key]['training'][0]['actual'][1]+=1
        with self.assertRaises(ValueError): d.select(self.trace,catalog=self.catalog)

    def test_persistent_reload_requires_external_approval(self):
        with TemporaryDirectory() as temp:
            path=Path(temp)/'catalog.json'
            run.write(path,dict(receipts=[self.receipt],digests=[digest(self.receipt)],reuse=[sample(6)]))
            expected=run.sha(path)
            self.assertEqual(d.select(sample(7),catalog=registry.load(path,expected))['origin'],'registry')
            path.write_bytes(path.read_bytes()+b' ')
            with self.assertRaises(ValueError): registry.load(path,expected)


class Repairs(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)/'evidence'
        prior=self.home/'prior'
        prior.mkdir(parents=True)
        for k,(name,source) in zip('ab',HELPERS.items()):
            files={name+'.py':source}
            run.write(prior/(k+'.reply'),dict(model=goal.trace66.CONFIG['model'],
                      message=dict(content=json.dumps(files))))
            receipt=dict(ticket=k,candidate=digest(files),reported_model=goal.trace66.CONFIG['model'])
            run.write(prior/(k+'-1.json'),receipt)
            run.write(prior/('review-'+k+'.json'),dict(receipt,status='PASS'))
        self.p=goal.make_plan(HELPERS)
        run.write(self.home/'plan.json',self.p)
        run.write(self.home/'protocol.json',dict(test=True))
        v=self.home.parent/'validation/independent'
        v.mkdir(parents=True)
        self.release=v/'release.json'
        self.answers=dict(r=dict(cause='B',block=1,local=0,expected=4,probe=15),
                          s=dict(cause='A',block=0,local=3,expected=3,probe=13))
        run.write(v/'answers.json',self.answers)
        (v/'FROZEN.sha256').write_bytes(b'test fixture')
        run.write(self.release,dict(status='PASS',plan_sha256=run.RAW,rule=goal.RULE,
            boundary=self.p['boundary'],answers_sha256=run.sha(v/'answers.json'),diagnoses=self.answers,
            observations=dict(r=dict(cause='double_start'),s=dict(cause='subtract_local')),
            frozen_sha256=run.sha(v/'FROZEN.sha256')))
        self.sent=[]
        self.failure=None
        for mock in [patch.object(run,'RELEASE',run.sha(self.release)),patch('tools.match61.check_local'),
                     patch.object(run.providers,'_request',self.reply),patch('builtins.print')]:
            mock.start()
            self.addCleanup(mock.stop)
        self.approval=run.permit(self.home)

    def reply(self,url,profile,key,body):
        request=json.loads(body)
        self.sent.append(request)
        n=len(self.sent)
        if self.failure=='timeout' and n==1:
            raise TimeoutError
        schema=request['format']['required']
        value=({'clip_positions.py':clip65.REFERENCE['clip_positions']} if 'clip_positions.py' in schema
               else dict(rule='i * width + local'))
        if n==1 and self.failure=='wrong':
            value['rule']='i * width'
        capped=n==1 and self.failure=='length'
        return json.dumps(dict(model=profile['model'],done=True,done_reason='length' if capped else 'stop',
                               eval_count=512 if capped else 32,prompt_eval_count=458,
                               message=dict(role='assistant',content=json.dumps(value)))).encode()

    def collect(self):
        run.collect(self.home,approval=self.approval)
        return judge69.prepare(self.home)

    def test_budget_order_and_formula(self):
        pins=self.collect()
        self.assertEqual(list(pins),list(goal.ORDER))
        self.assertEqual(pins['r-slot'],pins['s-slot'])
        self.assertEqual(len(self.sent),4)
        expected=[['rule'],['clip_positions.py'],['clip_positions.py'],['rule']]
        self.assertEqual([b['format']['required'] for b in self.sent],expected)
        for a,b in [(0,1),(2,3)]:
            facts=[self.sent[i]['messages'][1]['content'].rsplit('\n',1)[0] for i in (a,b)]
            self.assertEqual(*facts)
            self.assertIn(goal.RULE,facts[0])
            self.assertIn('local == -1',facts[0])
            self.assertIn('hit of 0 is valid',facts[0])

    def test_case_diagnoses(self):
        decisions,h=run.releases(self.home)
        self.assertEqual({k:d['answer'] for k,d in decisions.items()},self.answers)
        with self.assertRaises(ValueError):
            goal.payload(self.p,'r-slot',h['s'])

    def test_limit_continues(self):
        self.failure='length'
        results=self.collect()
        self.assertIsNone(results['r-slot'])
        self.assertTrue(all(v for k,v in results.items() if k!='r-slot'))
        self.assertEqual(len(self.sent),4)

    def test_timeout_continues(self):
        self.failure='timeout'
        results=self.collect()
        self.assertIsNone(results['r-slot'])
        self.assertEqual(len(self.sent),4)

    def test_wrong_patch_is_never_fixed_by_system(self):
        self.failure='wrong'
        self.assertIsNone(self.collect()['r-slot'])
        self.assertFalse((self.home/'candidates/r-slot.py').exists())

    def test_changed_release_blocks_requests(self):
        self.release.write_bytes(self.release.read_bytes()+b' ')
        with self.assertRaises(ValueError): self.collect()
        self.assertEqual(self.sent,[])

    def test_no_retry(self):
        self.collect()
        with self.assertRaises(ValueError): self.collect()
        self.assertEqual(len(self.sent),4)

    def test_changed_handoff(self):
        self.collect()
        path=self.home/'handoffs.json'
        data=run.read(path)
        data['s']['release']='0'*64
        path.write_text(json.dumps(data))
        with self.assertRaises(ValueError): run.verified(self.home)

    def test_altered_plan(self):
        path=self.home/'plan.json'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError): self.collect()
        self.assertFalse(self.sent)

    def test_no_approval(self):
        self.approval='unapproved'
        with self.assertRaises(ValueError): self.collect()
        self.assertFalse(self.sent)

    def test_edited_answer(self):
        self.collect()
        path=self.home/'calls/s-free-repair.reply'
        path.write_bytes(path.read_bytes()+b' ')
        with self.assertRaises(ValueError): judge69.prepare(self.home)

    def test_inspection_binding(self):
        pins=self.collect()
        pins['s-slot']='1'*64
        run.write(self.home/'inspection.json',dict(approval=self.approval,pins=pins,
                  closed_sha256=run.sha(self.home/'closed.json')))
        with patch('tools.judge66.integrate_pcm') as integrate,self.assertRaises(ValueError):
            judge69.audit(self.home)
        integrate.assert_not_called()
