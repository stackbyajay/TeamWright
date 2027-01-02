"""Offline checks using the shipped, manually inspected control functions only."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from aura import verify813
from aura.engineering import digest
from tests import test_dispatch813 as fixture
from tests.test_verify813 import SET_CONTROL, pin
from tools import reconcile813 as review, dispatch813 as run


class ReviewIntegrity(TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.Run.setUpClass()
        f=fixture.Run()
        f.setUp()
        try:
            cls.reports=[]
            cls.ballots=[]
            for p in (1,2):
                a=run._run(**f.args_for(p))
                f.tip=a['tip']
                votes=f.ballots(a)
                b=run._run(**f.args_for(p,'repair',votes))
                f.tip=b['tip']
                # Simulate an external report in memory. No live transport exists here.
                a['mode']=b['mode']='LIVE'
                cls.reports.extend([a,b])
                cls.ballots.append(votes)
        finally:
            f.doCleanups()

    def setUp(self):
        self.diag,self.rep,self.diag2,self.rep2=deepcopy(self.reports)
        self.votes,self.votes2=deepcopy(self.ballots)

    def measure(self,source):
        row=self.rep['rows']['state-01.repair']
        row.update(answer={'source':source},source_sha256=pin(source))
        return review.measure(self.diag,self.rep,self.votes,'state-01',pin(source))

    def test_substituted_counts_cannot_advance(self):
        starter=verify813._STARTERS['state-01']
        bad=self.measure(starter)
        self.assertEqual(bad['result']['candidate_failures'],254)
        good=verify813.verify('state-01',SET_CONTROL,pin(SET_CONTROL))
        forged=dict(bad,result=good)
        with self.assertRaisesRegex(ValueError,'fresh comparison'):
            review.acknowledge(self.diag,self.rep,self.votes,forged,digest(forged),
                               inspected_sha256=pin(starter))

    def test_verification_requires_explicit_inspection_and_reexecutes(self):
        ev=self.measure(SET_CONTROL)
        args=(self.diag,self.rep,self.votes,ev,digest(ev))
        with patch.object(verify813,'verify',wraps=verify813.verify) as fn:
            for bad in (None,'f'*64):
                with self.assertRaisesRegex(ValueError,'source inspection'):
                    review.acknowledge(*args,inspected_sha256=bad)
            fn.assert_not_called()
            result=review.acknowledge(*args,inspected_sha256=pin(SET_CONTROL))
            fn.assert_called_once_with('state-01',SET_CONTROL,pin(SET_CONTROL))
        self.assertEqual(result['status'],'OWNER_REVIEW')

    def test_zero_output_cannot_have_a_diagnosis_or_repair(self):
        for report,key,kwargs in [
                (self.diag,'audio-01.diagnose',{}),
                (self.rep,'state-01.repair',dict(prior=[deepcopy(self.reports[0])],votes=self.votes))]:
            usage=report['rows'][key]['usage']
            usage['thinking']+=usage['output']
            usage['output']=0
            with self.assertRaisesRegex(ValueError,'no output'):
                review.check(report,1,report['stage'],**kwargs)

    def test_prior_stages_must_be_revalidated(self):
        for k,value in [('uncertain',['audio-01.diagnose']),('mode','FIXTURE'),('attempts',10.0),
                        ('known_microusd',0),('run','other'),('panel',True)]:
            with self.subTest(field=k),self.assertRaises(ValueError):
                review.check(self.rep,1,'repair',prior=[dict(self.diag,**{k:value})],votes=self.votes)

    def test_bad_answer_requires_independent_usage_evidence(self):
        row=self.diag['rows']['audio-01.diagnose']
        row.pop('answer')
        row['status']='INVALID_ANSWER'
        with self.assertRaisesRegex(ValueError,'final provider usage'):
            review.check(self.diag,1,'diagnose')
        self.assertEqual(review.check(self.diag,1,'diagnose',confirmed_invalid=[digest(row)])
                         ['status']['audio-01.diagnose'],'INVALID_ANSWER')

    def test_all_stages_need_the_original_votes_and_costs(self):
        kwargs=dict(prior=[self.diag,self.rep,self.diag2],votes=self.votes2)
        with self.assertRaisesRegex(ValueError,'prior vote'):
            review.check(self.rep2,2,'repair',**kwargs)
        result=review.check(self.rep2,2,'repair',panel1_votes=self.votes,**kwargs)
        self.assertEqual(result['total_calls'],40)
        self.assertEqual(result['microusd'],40*37560)
        self.diag['rows']['state-01.diagnose']['usage']['input']+=1
        with self.assertRaisesRegex(ValueError,'unreconciled'):
            review.check(self.rep2,2,'repair',panel1_votes=self.votes,**kwargs)

    def test_mismatched_prior_cannot_trigger_execution(self):
        self.diag['mode']='FIXTURE'
        with patch.object(verify813,'verify') as fn,self.assertRaises(ValueError):
            self.measure(SET_CONTROL)
        fn.assert_not_called()

    def test_supplemental_veto_survives_a_false_primary_pass(self):
        mutant = SET_CONTROL.replace('add(change)', 'add(change & 65535)').replace(
            'discard(-change)', 'discard((-change) & 65535)')
        self.assertEqual(self.measure(mutant)['result']['status'], 'FAIL')
        # Inject a plausible false PASS into the primary grader on both reads.
        # The independent supplemental path must actually run on the faulty source.
        good = verify813.verify('state-01', SET_CONTROL, pin(SET_CONTROL))
        self.assertEqual(good['status'], 'PASS')
        with patch.object(verify813, 'verify', return_value=good):
            evidence = self.measure(mutant)
            self.assertEqual(evidence['supplemental']['status'], 'FAIL')
            self.assertEqual(evidence['supplemental']['passed'], 5)
            with self.assertRaisesRegex(ValueError, 'supplemental lease'):
                review.acknowledge(self.diag, self.rep, self.votes, evidence, digest(evidence),
                                   inspected_sha256=pin(mutant))
