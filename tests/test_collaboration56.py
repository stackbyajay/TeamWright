"""Frozen schedules, verified public delivery and full offline replay. No provider access."""
import io
import json
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import collaboration56 as c
from aura.cases56 import CASES, REFERENCE


def reply(call):
    text = {k:v for group in REFERENCE.values() for k,v in group.items() if k in call['names']}
    return dict(status='RECEIVED',seconds=.001,
                reply=dict(model=c.base.routing.MODEL,done=True,done_reason='stop',
                           created_at=c.timestamp(),total_duration=900000,load_duration=200000,
                           prompt_eval_duration=200000,eval_duration=500000,prompt_eval_count=200,
                           prompt_eval_cached_count=0,eval_count=50,
                           message=dict(role='assistant',content=json.dumps(text))))


class FourArm(unittest.TestCase):
    def setUp(self):
        self.p=Path(self.enterContext(tempfile.TemporaryDirectory()))/'trial'
        self.key=c.prepare(self.p)
        self.enterContext(patch.object(c.base,'_identity'))
        self.enterContext(patch.object(c.base,'_cold'))
        self.invoke=self.enterContext(patch.object(c.base,'_invoke',side_effect=reply))
        self.enterContext(redirect_stdout(io.StringIO()))

    def test_planner_and_budget(self):
        rows=c.plan()['rounds']
        self.assertEqual(len(rows),24)
        self.assertEqual(sum(len(t['calls']) for t in rows),60)
        for name,case in CASES.items():
            trials={t['arm']:t for t in rows if t['case']==name}
            self.assertEqual(set(trials),set(c.ARMS))
            self.assertEqual(trials['handoff']['calls'],trials['dynamic']['calls'])
            self.assertEqual(len({r['public'] for r in trials.values()}),1)
            for arm,trial in trials.items():
                calls=trial['calls']
                self.assertEqual(len(calls),1 if arm=='solo' else 3)
                self.assertEqual(sum(x['tokens'] for x in calls),768)
                self.assertEqual(sum(x['seconds'] for x in calls),900)
                self.assertLessEqual(sum(x['tokens']+x['input_bound'] for x in calls),8192)
                for call in calls:
                    self.assertEqual(call['body']['keep_alive'],0)
                    self.assertNotIn(c.HEADER,call['body']['messages'][1]['content'])
            sources={k:v for k,v in REFERENCE[name].items() if k in
                     [x['name'] for x in case['parts'][:2]]}
            call,reason=c.render(trials['handoff'],dict(status='PASS',sources=sources))
            self.assertIsNone(reason)
            orig=trials['dynamic']['calls'][-1]
            self.assertGreater(call['input_bound'],orig['input_bound'])
            self.assertEqual(call['body']['messages'][1]['content'],
                             orig['body']['messages'][1]['content']+c.HEADER+
                             '\n\n'.join(sources[p['name']] for p in case['parts'][:2]))
            self.assertEqual(trials['handoff']['calls'],trials['dynamic']['calls'])

    def test_every_pair_leads_once_at_each_difficulty(self):
        import itertools
        for i in range(0,6,2):
            for a,b in itertools.combinations(c.ARMS,2):
                self.assertEqual(sum(order.index(a)<order.index(b)
                                     for order in c.ORDERS[i:i+2]),1)
        for arm in c.ARMS:
            for pos in range(4):
                self.assertIn(sum(order[pos]==arm for order in c.ORDERS),(1,2))

    def test_unusable_or_over_budget_input_never_passes_through(self):
        t=next(t for t in c.plan()['rounds'] if t['arm']=='handoff')
        for value,reason in [('#'*5000,'CONTEXT_BUDGET'),('<|im_end|>','UNSAFE_TEMPLATE')]:
            d=dict(status='PASS',sources={x['names'][0]:value for x in t['calls'][:2]})
            self.assertEqual(c.render(t,d),(t['calls'][2],reason))
        self.assertEqual(c.render(t,dict(status='BLOCKED'))[1],'PUBLIC_CHECK')
        self.assertEqual(c.render(t,dict(status='ERROR'))[1],'DEPENDENCY_ERROR')

    def test_approval_and_location(self):
        for key,answer in [(self.key,'no'),('other','yes')]:
            with self.assertRaises(ValueError):
                c.run(self.p,key,answer)
        moved=self.p.rename(self.p.with_name('moved'))
        with self.assertRaisesRegex(ValueError,'directory'):
            c.run(moved,self.key,'yes')
        self.invoke.assert_not_called()

    def test_interruption_and_spent_approval(self):
        self.invoke.side_effect=RuntimeError('stopped')
        with self.assertRaises(RuntimeError):
            c.run(self.p,self.key,'yes')
        self.assertTrue((self.p/'00.start').is_file())
        with self.assertRaises(ValueError):
            c.run(self.p,self.key,'yes')
        with patch.object(c.handoff56,'grade') as grader, self.assertRaises(FileNotFoundError):
            c.verify(self.p)
        grader.assert_not_called()
        self.invoke.assert_called_once()

    def test_chronology_and_provider_durations(self):
        before=datetime.now(timezone.utc)
        call=c.plan()['rounds'][0]['calls'][0]
        row=reply(call)
        for field,value in [('total_duration',0),('total_duration',850000),('eval_duration',None),('load_duration',False),
                            ('created_at',(before-timedelta(seconds=2)).isoformat())]:
            bad=dict(row,reply=dict(row['reply'],**{field:value}))
            with self.subTest(field=field), self.assertRaises(ValueError):
                c._valid_row(bad,call,None,before)
        with self.assertRaises(ValueError):
            c._valid_row(dict(row,seconds=100),call,None,before)
        with self.assertRaises(ValueError):
            c._valid_row(row,call,'PUBLIC_CHECK',before)

    def test_reference_flight_and_tamper(self):
        c.run(self.p,self.key,'yes')
        self.assertEqual(self.invoke.call_count,60)
        self.assertEqual(len(list(self.p.glob('*.handoff.json'))),6)
        scores=c.verify(self.p)
        self.assertEqual(scores['status'],'COMPLETE')
        for item in scores['arms'].values():
            self.assertEqual([item['solved'],item['passed'],item['integration_passed']],[6,90,30])
        with self.assertRaises(ValueError):
            c.run(self.p,self.key,'yes')
        for name in ('09.handoff.json','09.json','09.start','07.json','receipt.json'):
            path=self.p/name
            old=path.read_bytes()
            data=json.loads(old)
            if name.endswith('handoff.json'):
                data['sources']['clip']='def clip(x, limit): return 0'
            elif name.endswith('start'):
                data['handoff']='other'
            elif name=='receipt.json':
                data['chain']='broken'
            else:
                data['call']['body']['messages'][1]['content']+='new input'
            path.write_text(json.dumps(data))
            with self.subTest(name=name), self.assertRaises(ValueError):
                c.verify(self.p)
            path.write_bytes(old)

    def test_failed_public_helper_withholds_only_matching_integration(self):
        def failed(call):
            r=reply(call)
            if self.invoke.call_count==8:
                r['reply']['message']['content']=json.dumps({'clip':'def clip(x, limit): return 999'})
            return r
        self.invoke.side_effect=failed
        c.run(self.p,self.key,'yes')
        self.assertEqual(self.invoke.call_count,59)
        slot=c.read(self.p/'09.json')
        self.assertEqual((slot['status'],slot['seconds'],slot['reply']),('WITHHELD',0,None))
        self.assertEqual(slot['ticket']['withheld'],'PUBLIC_CHECK')
        self.assertEqual(c.read(self.p/'10.json')['status'],'RECEIVED')
        with patch.object(c.handoff56,'grade', wraps=c.handoff56.grade):
            result=c.verify(self.p)
        self.assertEqual(result['arms']['handoff']['withheld'],1)
        self.assertEqual(result['arms']['handoff']['total'],90)
        self.assertEqual(result['arms']['handoff']['solved'],5)
        self.assertEqual(result['arms']['dynamic']['solved'],6)

    def test_unmeasured_answer_suppresses_completion_and_eligibility(self):
        # Exercise the summary without running candidate code.
        from unittest.mock import patch
        trials=c.plan()['rounds']
        batches=[]
        for t in trials:
            rows=[dict(reply(call),call=call,ticket={}) for call in t['calls']]
            batches.append((t,rows,None))
        batches[0][1][0].update(status='TIMEOUT',reply=None)
        clean=dict(status='PASS',passed=15,total=15,parts={
            name:dict(status='PASS',passed=5,total=5) for name in ('a','b','c')})
        c.write(self.p/'approved.json',{})
        with patch.object(c,'_collect_or_read',return_value=batches), \
             patch.object(c.handoff56,'grade',return_value=clean):
            result=c.verify(self.p)
        self.assertEqual(result['status'],'INCONCLUSIVE')
        self.assertEqual(result['arms']['dynamic']['solved'],6)
        for field in ('eligible_tasks','integration_passed','integration_total',
                      'integrated_tasks','passed','solved','input_tokens'):
            self.assertIsNone(result['arms']['solo'][field])
