"""Non-billable control tests. No credential, service connection or live state."""
import time
from hashlib import sha256
from pathlib import Path
import tempfile
from unittest import TestCase
from unittest.mock import patch
from tools import dispatch813 as d
from tests.test_carbon813 import response


class Run(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.m=d.manifest()
        cls.env=d.environment(cls.m,'FIXTURE')
        cls.tags={d.digest(d.carbon.build(task,s)):(k,s) for k,task in d.TASKS.items()
                  for s in d.STAGES}

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name)
        self.calls=[]
        self.tip=d.digest([d.RUN,self.env,'FIXTURE'])
        self.codes={k:sha256(('mock'+k).encode()).hexdigest() for k in d.RELEASES}
        patcher=patch.dict(d.RELEASES,self.codes)
        patcher.start()
        self.addCleanup(patcher.stop)

    def transport(self,body):
        tag,s=self.tags[d.digest(body)]
        self.assertNotIn((tag,s),self.calls)
        self.calls.append((tag,s))
        if s=='repair':
            return response(dict(source='inert placeholder'))
        return response(dict(d.q.checks.probe_key(tag),line=d.q.LINES[tag][0],
                        cause='synthetic',distinguishing=d.q.checks.distinguishing_probe(tag)))

    def args_for(self,p=1,s='diagnose',votes=None):
        key=s+str(p)
        targets=d.ids(p) if s=='diagnose' else sorted(votes)
        release=dict(token='mock'+key,manifest=d.digest(self.m),run=d.RUN,stage=key,tip=self.tip,
                     targets=targets,votes_sha256=d.digest(votes))
        pf=dict(run=d.RUN,panel=p,stage=s,environment=self.env,checked_utc=int(time.time()),
                **dict.fromkeys(d.CHECKS,True))
        return dict(home=self.home,p=p,stage=s,m=self.m,mode='FIXTURE',preflight=pf,
                    release=release,votes=votes,transport=self.transport)

    def ballots(self,report):
        js={t:dict(why='fixture',mechanism=True,accurate=True,no_fix=True)
            for t in d.ids(report['panel']) if report['rows'][t+'.diagnose']['status']=='EXACT'}
        both={a:d.prepare_votes(report,a,js) for a in ('muse','chatgpt')}
        return {t:dict(commits={a:v[0][t] for a,v in both.items()},
                       readings={a:v[1][t] for a,v in both.items()}) for t in js}

    def test_full_campaign_replay_and_budget(self):
        for p in (1,2):
            first=self.args_for(p)
            r=d._run(**first)
            self.tip=r['tip']
            self.assertEqual(len(r['rows']),10)
            with self.assertRaises(ValueError):
                d._run(**first)
            second=self.args_for(p,'repair',self.ballots(r))
            r=d._run(**second)
            self.tip=r['tip']
            self.assertEqual(len(r['rows']),10)
            with self.assertRaises(ValueError):
                d._run(**second)
            self.assertEqual(r['cumulative_microusd'],p*20*(4*1090+20*1660))
        self.assertEqual(len(set(self.calls)),40)
        self.assertLessEqual(len(self.calls)*d.MAX_STAGE,d.CAP)

    def test_unauthorized_and_drift(self):
        for k in d.CHECKS:
            a=self.args_for()
            a['preflight'][k]=1
            with self.assertRaises(ValueError):
                d._run(**a)
        for field in ('stage','token','run','manifest','targets','tip'):
            a=self.args_for()
            a['release'][field]='x'
            with self.assertRaises(ValueError):
                d._run(**a)
        with self.assertRaises(ValueError):
            d._run(**self.args_for(2))
        with self.assertRaises(ValueError):
            d._run(**self.args_for(1,'repair',{}))
        self.assertEqual(self.calls,[])

    def test_hold_unknown_reentry(self):
        a=self.args_for()
        def bad(body):
            self.transport(body)
            raise TimeoutError()
        r=d._run(**dict(a,transport=bad))
        self.assertEqual(r['uncertain'],['audio-01.diagnose'])
        self.assertEqual(r['attempts'],1)
        self.assertIsNone(r['cumulative_microusd'])
        self.assertEqual(r['reserved_unknown_microusd'],d.MAX_STAGE)
        with self.assertRaises(ValueError):
            d._run(**a)
        self.assertEqual(len(self.calls),1)

    def test_lost_response_is_consumed(self):
        a=self.args_for()
        def crash(body):
            self.transport(body)
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            d._run(**dict(a,transport=crash))
        with self.assertRaises(ValueError):
            d._run(**a)
        self.assertEqual(len(self.calls),1)

    def test_lost_files_detected(self):
        a=self.args_for()
        d._run(**a)
        for suffix in ('reserved','receipt'):
            (self.home/('boundaries-02.diagnose.'+suffix)).unlink()
        with self.assertRaises(ValueError):
            d._run(**a)
        self.assertEqual(len(self.calls),10)

    def test_resume_only_unstarted(self):
        a=self.args_for()
        def stop_after_second(path,label,entry):
            if label=='bitmasks-01.diagnose.reserved':
                raise KeyboardInterrupt()
            real(path,label,entry)
        real=d.record
        with patch.object(d,'record',stop_after_second), self.assertRaises(KeyboardInterrupt):
            d._run(**a)
        self.assertEqual(len(self.calls),2)
        self.assertEqual(d._run(**a)['attempts'],10)
        self.assertEqual(len(self.calls),10)

    def test_bad_output_dissent_and_commitment_change(self):
        a=self.args_for()
        def bad(body):
            data=self.transport(body)
            return response('truncated') if len(self.calls)==1 else data
        r=d._run(**dict(a,transport=bad))
        self.assertEqual(r['rows']['audio-01.diagnose']['status'],'INVALID_ANSWER')
        self.assertEqual(r['cumulative_microusd'],10*(4*1090+20*1660))
        self.tip=r['tip']
        votes=self.ballots(r)
        row=votes['state-01']
        row['readings']['muse']['accurate']=False
        b=self.args_for(1,'repair',votes)
        with self.assertRaises(ValueError):
            d._run(**b)
        row['commits']['muse']=d.hand.commitment(d.hand.plan_for('state-01',self.env),
             r['rows']['state-01.diagnose']['answer'],row['readings']['muse'])
        b['release']['targets'].remove('state-01')
        b['release']['votes_sha256']=d.digest(votes)
        self.assertEqual(len(d._run(**b)['rows']),8)
        self.assertEqual(len(self.calls),18)
