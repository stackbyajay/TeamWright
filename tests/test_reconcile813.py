"""In-memory fake receipts for a reviewer. No live calls, no generated code executed."""
from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from tests import test_dispatch813 as flow
from tools import reconcile813 as rec, dispatch813 as d


class OfflineReview(TestCase):
    @classmethod
    def setUpClass(cls):
        flow.Run.setUpClass()
        run=flow.Run()
        run.setUp()
        try:
            cls.diag=d._run(**run.args_for())
            run.tip=cls.diag['tip']
            cls.votes=run.ballots(cls.diag)
            cls.rep=d._run(**run.args_for(1,'repair',cls.votes))
            # Simulate an external LIVE claim in memory only.
            cls.diag['mode']=cls.rep['mode']='LIVE'
        finally:
            run.doCleanups()

    def test_audit_reports(self):
        self.assertEqual(rec.check(self.diag,1,'diagnose')['calls'],10)
        self.assertEqual(rec.check(self.rep,1,'repair',prior=[self.diag],
                                   votes=self.votes)['total_calls'],20)
        with self.assertRaises(ValueError):
            rec.check(self.rep,1,'repair',votes=self.votes)

    def test_reject_misgraded_missing_duplicate_stale_and_tampered(self):
        k='audio-01.diagnose'
        other='audio-02.diagnose'
        for mutation in (lambda r:r.update(uncertain=[k]),lambda r:r.update(cumulative_microusd=0),
                         lambda r:r.update(mode='FIXTURE'),lambda r:r['rows'].pop(k),
                         lambda r:r['rows'][k].update(status='WRONG'),
                         lambda r:r['rows'][k]['answer'].update(line=77),
                         lambda r:r['rows'][k]['usage'].update(cached=True),
                         lambda r:r['rows'][k].update(reservation=r['rows'][other]['reservation'])):
            data=deepcopy(self.diag)
            mutation(data)
            with self.assertRaises(ValueError):
                rec.check(data,1,'diagnose')
        data=deepcopy(self.rep)
        data['rows']['state-01.repair']['answer']['source']='changed'
        with self.assertRaises(ValueError):
            rec.check(data,1,'repair',prior=[self.diag],votes=self.votes)

    def test_commitments_and_disclosures(self):
        def split(key):
            return {a:{t:deepcopy(v[key][a]) for t,v in self.votes.items()} for a in ('muse','chatgpt')}
        c,r=split('commits'),split('readings')
        self.assertEqual(rec.combine(self.diag,c,r),(self.votes,sorted(self.votes)))
        r['chatgpt']['audio-01']['why']='changed'
        with self.assertRaises(ValueError):
            rec.combine(self.diag,c,r)

    def test_measurement_and_lead_are_separate(self):
        pin=self.rep['rows']['audio-01.repair']['source_sha256']
        with patch.object(rec.verify813,'verify',return_value={'status':'FAIL'}) as fn:
            with self.assertRaises(ValueError):
                rec.measure(self.diag,self.rep,self.votes,'audio-01','1'*64)
            fn.assert_not_called()
            row=rec.measure(self.diag,self.rep,self.votes,'audio-01',pin)
            fn.assert_called_once()
        for lead in ('f'*64,d.digest(row)):
            with self.assertRaises(ValueError):
                rec.acknowledge(self.diag,self.rep,self.votes,row,lead)
