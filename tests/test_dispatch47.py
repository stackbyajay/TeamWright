"""Regressions for the owner-approved, one-call routing path. All transports are offline."""
import json
import os
from pathlib import Path
from shutil import copytree
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from aura import dialogue, manager, providers, routing, worker
from aura.pool import run_wave
from aura.progress import progress
from aura.queue import Queue
from tests.test_routing47 import issued, signed, LOCAL, rule, BASIS
from tools.check_supervision47 import setup

BASE = Path(__file__).parent
CUSTOM = dict(kind='custom',model='fixture',adapter='tests.pool_adapter:offline',
              max_tokens=42,timeout=3)


class Dispatch(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = self.folder/'run'
        self.project = self.folder/'project'
        self.q = Queue(self.root/'run.db')
        self.enterContext(patch.object(providers, '_request', side_effect=AssertionError('no network')))

    def start(self, config=CUSTOM):
        copytree(BASE/'fixtures/summary',self.project)
        path=self.project/'design.json'
        spec=dialogue.read(path)
        needs={x['module']:['count'] for x in spec['contracts']}
        spec['routing']=dict(needs=needs,profiles=dict(main=routing.describe(config,['count'])),records=[])
        path.write_text(json.dumps(spec))
        self.config=config
        dialogue.begin(self.root,self.project)
        # An in-memory transport stub is required by the hosted identity probes.
        dialogue.respond(self.root,'yes',fixture=config['kind']=='custom')

    def answer(self, name):
        s=self.q.snapshot()
        path,=s['plan']['jobs'][name]['files']
        return dict(ticket=s['tasks'][name]['ticket'],files={path:(self.project/'reference'/path).read_text()})

    def generate(self, name, *, snapshot=None, config=None, label='main'):
        return worker.generate(self.q,snapshot or self.q.snapshot(),name,config or self.config,
                               self.root/'proposals'/(name+'-1.json'),profile=label)

    def propose(self,name):
        answer=self.answer(name)
        with patch.object(providers,'_custom',return_value=answer):
            self.generate(name)
        return answer

    def complete(self,name):
        manager.dispatch(self.root)
        h=self.q.submit(name,self.propose(name),worker='provider-'+name)
        self.assertEqual(self.q.check(name,'quality',h)['status'],'PASS')

    def test_no_manual_or_wrong_profile_pickup(self):
        self.start()
        step=self.q.snapshot()['tasks']['a']
        with self.assertRaises(ValueError):
            self.q.pickup('a',step['builder'],step['ticket'],'other')
        with self.assertRaises(ValueError):
            self.q.submit('a',self.answer('a'))
        with self.assertRaises(ValueError):
            run_wave(self.root,CUSTOM)
        with patch.object(providers,'propose',side_effect=AssertionError):
            for opts in [dict(label='other'),dict(config=dict(CUSTOM,timeout=4))]:
                with self.assertRaises(ValueError):
                    self.generate('a',**opts)
        self.assertNotIn('worker',self.q.snapshot()['tasks']['a'])

    def test_replaced_packet_or_snapshot_costs_no_pickup(self):
        self.start()
        snap=self.q.snapshot()
        snap['plan']['jobs']['a']['brief']+='drift'
        with patch.object(providers,'propose',side_effect=AssertionError):
            with self.assertRaises(ValueError):
                self.generate('a',snapshot=snap)
            (self.root/'outbox/a-1.json').write_text('{}')
            with self.assertRaises(ValueError):
                self.generate('a')
        self.assertNotIn('worker',self.q.snapshot()['tasks']['a'])

    def test_missing_key_is_not_a_failed_attempt(self):
        self.start(dict(kind='openai',model='alpha',key_env='TEST_AURA_47_MISSING'))
        with patch.dict(os.environ,TEST_AURA_47_MISSING=''), self.assertRaises(ValueError):
            self.generate('a')
        self.assertNotIn('worker',self.q.snapshot()['tasks']['a'])

    def test_hosted_mismatch_never_reaches_submission(self):
        self.start(dict(kind='openai',model='alpha',endpoint='http://localhost/v1/chat/completions'))
        def transport(packet, config, *, receipt, usage):
            receipt['reported_model']='other'
            return self.answer('a')
        with patch.object(providers,'propose',side_effect=transport),self.assertRaises(ValueError):
            self.generate('a')
        self.assertFalse((self.root/'proposals/a-1.json').exists())
        self.assertEqual(progress(self.root)['tasks']['a']['failure'],'INVALID_PROPOSAL')

    def test_preinspection_drift_and_disappearance(self):
        self.start()
        answer=self.propose('a')
        file=self.root/'receipts/a-1.json'
        receipt=dialogue.read(file)
        receipt['max_output']=900
        file.write_text(json.dumps(receipt))
        with self.assertRaises(ValueError):
            self.q.submit('a',answer,worker='provider-a')
        self.assertEqual(progress(self.root)['tasks']['a']['stage'],'INVALID_ARTIFACTS')
        file.unlink()
        (self.root/'proposals/a-1.json').unlink()
        self.assertEqual(progress(self.root)['tasks']['a']['stage'],'INCOMPLETE_ARTIFACTS')

    def test_no_lease_for_damaged_handoff_and_recovery(self):
        self.start()
        self.complete('a')
        self.complete('b')
        self.assertEqual(run_wave(self.root,None,task_id='a',routing_file=self.folder/'none'),{})
        self.assertEqual(self.q.snapshot()['tasks']['c']['attempt'],0)
        file=self.root/'receipts/a-1.json'
        original=file.read_bytes()
        file.unlink()
        report=manager.dispatch(self.root,detailed=True)
        self.assertEqual(report['dispatchable'],[])
        self.assertIn('a',report['issues'])
        self.assertEqual(report['tasks']['c']['stage'],'MISSING_HANDOFF')
        with self.assertRaises(ValueError):
            self.q.claim('c','engineer-c')
        self.assertEqual(self.q.snapshot()['tasks']['c']['attempt'],0)
        file.write_bytes(original)
        self.complete('c')
        self.assertEqual(self.q.join('quality')['status'],'PASS')
        file.unlink()
        report=progress(self.root)
        self.assertEqual(report['integration'],'UNVERIFIED')
        self.assertEqual(report['next_owner'],'programme')
        self.assertIn('a',report['issues'])
        with self.assertRaises((ValueError,OSError)):
            manager.export(self.root)

    def test_changed_review_prevents_descendant(self):
        self.start()
        self.complete('a')
        self.complete('b')
        with self.q.transaction() as (state, _):
            state['tasks']['a']['history'][0]['private']['errors']=2
        board=manager.dispatch(self.root,detailed=True)
        self.assertFalse(board['dispatchable'])
        self.assertIn('a',board['issues'])
        self.assertEqual(self.q.snapshot()['tasks']['c']['attempt'],0)

    def test_inconsistent_qualification_history_rejected(self):
        desc=routing.describe(LOCAL,[])
        r1=issued('coder',desc,['parse'])
        r2=issued('coder',desc,['validate'],2)
        for invalid in [signed(r2,task='b',mission=r1['mission']),signed(r2,receipt=r1['receipt'])]:
            with self.assertRaises(ValueError):
                routing.plan(rule({'coder':desc},[r1,invalid]),BASIS)

    def test_cli_holds_only_missing_profile_and_resumes_once(self):
        p,cfg=setup(self.folder/'inputs')
        dialogue.begin(self.root,p)
        dialogue.respond(self.root,'yes',fixture=True)
        original=cfg.read_text()
        cfg.write_text(original.replace('profiles.signals','profiles.unavailable'))
        def run(code):
            step=subprocess.run([sys.executable,'-B','-m','aura','supervise',str(self.root),
                                 '--config',str(cfg)],capture_output=True,text=True,
                                cwd=BASE.parent,timeout=45)
            self.assertEqual(step.returncode,code,step.stderr)
            return json.loads(step.stdout)
        first=run(1)
        self.assertEqual(first['outcomes'],dict(a='PROFILE_UNAVAILABLE',b='AWAITING_INSPECTION'))
        self.assertNotIn('a',first['supervision']['ready'])
        self.assertIn('a',first['issues'])
        self.assertNotIn('worker',self.q.snapshot()['tasks']['a'])
        cfg.write_text(original)
        self.assertEqual(run(0)['outcomes'],dict(a='AWAITING_INSPECTION'))
        self.assertEqual(run(0)['outcomes'],{})
        self.assertEqual(sum(e['action']=='PICKUP' for e in self.q.snapshot()['events']),2)

    def test_concurrent_pickup_supersedes_a_missing_profile_report(self):
        import argparse
        from aura import __main__ as cli
        self.start()
        self.propose('a')
        self.propose('b')
        args = argparse.Namespace(command='supervise', run=self.root, manager=None,
                                  config=self.folder/'partial.toml', task=None)
        with patch('aura.pool.run_wave',return_value={'b':'PROFILE_UNAVAILABLE'}), \
                patch.object(cli,'output') as output:
            self.assertEqual(cli.parallel(args),0)
        row = output.call_args.args[0]
        self.assertEqual(row['outcomes'],{})
        self.assertEqual(row['inspections'],['a','b'])
        self.assertEqual(row['supervision']['tasks']['b']['stage'],'AWAITING_INSPECTION')

    def test_rejected_changes_cannot_lose_their_review(self):
        self.start()
        handle = self.q.submit('a',self.propose('a'),worker='provider-a')
        self.q.request_changes('a','quality',handle,'No execution permitted.')
        state = self.q.snapshot()
        self.assertEqual(progress(self.root,state=state)['supervision']['evidence_gaps'],[])
        state['tasks']['a']['history']=[]
        self.assertEqual(progress(self.root,state=state)['supervision']['evidence_gaps'],['a'])
        state=self.q.snapshot()
        state['tasks']['a']['history'][0]['reason']='changed'
        self.assertEqual(progress(self.root,state=state)['supervision']['evidence_gaps'],['a'])

    def test_failure_summary_detects_removed_public_ids(self):
        self.start()
        answer=self.answer('a')
        answer['files']['build_log.py']='def count(text): return 0\n'
        with patch.object(providers,'_custom',return_value=answer):
            self.generate('a')
        h=self.q.submit('a',answer,worker='provider-a')
        self.assertEqual(self.q.check('a','quality',h)['status'],'FAIL')
        state=self.q.snapshot()
        self.assertEqual(progress(self.root,state=state)['supervision']['evidence_gaps'],[])
        state['tasks']['a']['history'][0]['public']['failed_ids']=[]
        self.assertEqual(progress(self.root,state=state)['supervision']['evidence_gaps'],['a'])
