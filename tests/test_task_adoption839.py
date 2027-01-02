"""Paperclip-inspired task override and scoped delegation, tested without external calls."""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import json
from pathlib import Path
import shutil
import tempfile
import time
from unittest import TestCase
from unittest.mock import patch

from aura import design, dialogue, manager, providers, routing, worker
from aura.audit import _schedule, audit
from aura.engineering import ROOT
from aura.queue import Queue
from aura.scoped import Delegations
from tests.test_scoped_dispatch import PROJECT as DELEGATION_PROJECT, local

PROJECT = ROOT/'tests/fixtures/summary'
DEFAULT = dict(kind='ollama', model='default-local:3b', max_tokens=1024, timeout=600)
OVERRIDE = dict(kind='ollama', model='specific-local:7b', max_tokens=1024, timeout=600)
LIMITS = dict(tokens_per_call=1024, seconds_per_call=600)
ROW = dict(profile='specific', output_tokens=200, seconds=90, max_micro_usd=0, not_before=0)


def spec(row=None):
    data = dialogue.read(PROJECT/'design.json')
    data['routing'] = dict(needs={x['module']:['python'] for x in data['contracts']},
                           profiles={'default': routing.describe(DEFAULT, ['python']),
                                     'specific': routing.describe(OVERRIDE, ['python'])},
                           records=[], overrides={'build_log': dict(ROW if row is None else row)})
    return data


class Override(TestCase):
    def test_exact_one_task_and_return_to_default(self):
        d = spec()
        rec = design.design(d)['recommendation']
        assignments = rec['routing']['assignments']
        self.assertEqual(assignments['a']['override'], ROW)
        self.assertEqual([assignments[n]['profile'] for n in 'abc'], ['specific','default','default'])
        self.assertNotIn('override', assignments['b'])
        self.assertEqual(rec['compute']['output_ceiling'], 2248)
        self.assertEqual(rec['compute']['serialized_seconds'], 1290)
        baseline = deepcopy(d)
        baseline['routing'].pop('overrides')
        self.assertTrue(all(r['profile']=='default' for r in
                            design.design(baseline)['recommendation']['routing']['assignments'].values()))

    def test_denied_cost_limit_or_multiple_jobs(self):
        for changes in (dict(max_micro_usd=1), dict(max_micro_usd=False), dict(output_tokens=1025),
                        dict(seconds=601), dict(not_before=True), dict(profile='unknown'),
                        dict(seconds=0), dict(extra='secret')):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                design.design(spec(dict(ROW, **changes)))
        d = spec()
        d['routing']['overrides']['build_target'] = dict(ROW)
        with self.assertRaises(ValueError):
            design.design(d)
        hosted = spec()
        hosted['routing']['profiles']['specific'] = routing.describe(
            dict(kind='openai', model='remote', key_env='UNUSED'), ['python'])
        with self.assertRaises(ValueError):
            design.design(hosted)

    def test_ineligible_route_does_not_fall_back(self):
        d = spec()
        d['routing']['profiles']['specific'] = routing.describe(OVERRIDE, ['wrong'])
        rec = design.design(d)['recommendation']
        self.assertEqual(rec['routing']['assignments'].keys(), {'b','c'})
        self.assertTrue(any('no fallback' in text for text in rec['blockers']))

    def test_remote_or_keyed_transport_denied_before_lookup(self):
        for cfg in (dict(OVERRIDE, endpoint='http://192.168.10.30:11434/api/chat'),
                    dict(OVERRIDE, key_env='NEVER_READ')):
            d = spec()
            d['routing']['profiles']['specific'] = routing.describe(cfg, ['python'])
            plan = design.design(d)['recommendation']
            state = dict(plan={'scope': {'recommendation': plan}})
            with patch('aura.providers._key', side_effect=AssertionError) as key:
                with self.assertRaisesRegex(ValueError, 'local Ollama'):
                    worker.check_route(state, 'a', 'specific', cfg)
                key.assert_not_called()

    def create(self, row=None):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        project = shutil.copytree(PROJECT, home/'project')
        (project/'design.json').write_text(json.dumps(spec(row)))
        run = home/'run'
        dialogue.begin(run, project)
        dialogue.respond(run, 'yes')
        return project, run, Queue(run/'run.db')

    def raw(self, project, q, name, config):
        filename, = q.snapshot()['plan']['jobs'][name]['files']
        source = (project/'reference'/filename).read_text()
        return json.dumps(dict(done=True, done_reason='stop', model=config['model'],
                               prompt_eval_count=20, eval_count=5,
                               message=dict(role='assistant',
                                            content=json.dumps({filename:source})))).encode()

    def test_real_queue_mock_transport_caps_and_receipt_replay(self):
        project, run, q = self.create()
        for name in 'abc':
            config = OVERRIDE if name=='a' else DEFAULT
            profile = 'specific' if name=='a' else 'default'
            path = run/'proposals'/f'{name}-1.json'
            with patch.object(providers, '_request', return_value=self.raw(project,q,name,config)) as http:
                receipt = worker.generate(q,q.snapshot(),name,config,path,profile=profile)
                self.assertEqual(http.call_count,1)
                body=json.loads(http.call_args.args[3])
                self.assertEqual(body['model'], config['model'])
                self.assertEqual(body['options']['num_predict'], 200 if name=='a' else 1024)
                self.assertEqual(receipt['timeout_seconds'], 90 if name=='a' else 600)
                with self.assertRaises(ValueError):
                    worker.generate(q,q.snapshot(),name,config,path,profile=profile)
                self.assertEqual(http.call_count,1)
            handle=q.submit(name,dialogue.read(path),worker='provider-'+name)
            self.assertEqual(q.check(name,'quality',handle)['status'],'PASS')
            manager.dispatch(run)
        self.assertEqual(q.join('quality')['status'],'PASS')
        manager.export(run)
        self.assertEqual(audit(project,run,rerun=True)['rerun'],'PASS')

    def test_backoff_does_not_take_slot_or_dispatch_fallback(self):
        project,run,q=self.create(dict(ROW,not_before=int(time.time())+600))
        state=q.snapshot()
        self.assertEqual(state['tasks']['a']['attempt'],0)
        self.assertEqual(state['tasks']['b']['state'],'BUILDING')
        self.assertFalse((run/'outbox/a-1.json').exists())
        with patch.object(providers,'_request',side_effect=AssertionError) as http:
            with self.assertRaisesRegex(ValueError,'backoff'):
                q.claim('a','engineer-a')
            with self.assertRaisesRegex(ValueError,'backoff'):
                worker.check_route(state,'a','specific',OVERRIDE)
            http.assert_not_called()
        _schedule(q.snapshot())

    def test_task_rate_limit_consumes_one_attempt_without_switch(self):
        _,run,q=self.create()
        before=q.snapshot()
        with patch.object(providers,'_request',side_effect=ValueError('ollama returned HTTP 429')) as http:
            for _ in range(2):
                with self.assertRaises(ValueError):
                    worker.generate(q,q.snapshot(),'a',OVERRIDE,run/'proposals/a-1.json',profile='specific')
            self.assertEqual(http.call_count,1)
        self.assertEqual(q.snapshot()['tasks']['a']['state'],'BLOCKED')
        self.assertEqual(before['plan']['scope']['recommendation']['routing']['assignments']['b']['profile'],
                         'default')

    def test_backoff_resumes_only_after_bound(self):
        until=int(time.time())+60
        _,run,q=self.create(dict(ROW,not_before=until))
        future=Queue(run/'run.db',clock=lambda:until+1)
        future.claim('a','engineer-a')
        self.assertEqual(future.snapshot()['tasks']['a']['attempt'],1)
        _schedule(future.snapshot())

    def test_capacity_profile_keeps_override_inside_same_budget(self):
        from tests.test_capacity48 import sized
        d=sized()
        module=next(iter(d['routing']['needs']))
        d['routing']['overrides']={module:dict(profile='local_coder',output_tokens=1024,
                                               seconds=600,max_micro_usd=0,not_before=0)}
        # Respect the fixture's existing per-call maximum, never increase it.
        row=d['routing']['overrides'][module]
        row['output_tokens']=min(row['output_tokens'],d['limits']['tokens_per_call'])
        row['seconds']=min(row['seconds'],d['limits']['seconds_per_call'])
        rec=design.design(d)['recommendation']
        task=next(k for k,v in rec['basis'].items() if v['module']==module)
        if task in rec['routing']['assignments']:
            self.assertEqual(rec['routing']['assignments'][task]['override'],row)
            self.assertLessEqual(rec['capacity']['tasks'][task]['output_limit'],row['output_tokens'])
            self.assertLessEqual(rec['capacity']['tasks'][task]['budget_ms'],1000*row['seconds'])
        else:
            self.fail('valid capacity override failed to select its profile')

    def test_wrong_profile_denied_without_reservation(self):
        _,run,q=self.create()
        before=q.snapshot()
        with patch.object(providers,'_request',side_effect=AssertionError) as http:
            with self.assertRaisesRegex(ValueError,'approved assignment'):
                worker.generate(q,before,'a',DEFAULT,run/'proposals/a-1.json',profile='default')
            http.assert_not_called()
        self.assertNotIn('worker',q.snapshot()['tasks']['a'])


class Scoped(TestCase):
    def setUp(self):
        home=Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.project=shutil.copytree(DELEGATION_PROJECT,home/'project')
        self.run=home/'run'
        dialogue.begin(self.run,self.project)
        dialogue.respond(self.run,'yes',fixture=True)
        self.q=Queue(self.run/'run.db')
        self.now=100
        self.service=Delegations(self.run,clock=lambda:self.now)

    def test_grants_cannot_read_or_dispatch_other_team_or_approve(self):
        left=self.service.issue('engineering-1','a')
        right=self.service.issue('engineering-2','c',allow_dispatch=True)
        for token, action, task in [(left,'view','c'),(right,'view','a'),(left,'dispatch','a'),
                                    (right,'verify','c'),(right,'cancel','c'),('0'*64,'view','a')]:
            with self.subTest(action=action, task=task),self.assertRaises(ValueError):
                self.service.use(token,action,task)
        with self.assertRaises(ValueError):
            self.service.issue('engineering-1','c',allow_dispatch=True)
        self.assertEqual(self.service.use(left,'view','a').keys(),
                         {'task','state','attempt','unmet_dependencies','action',
                          'authority','approval_granted','provider_calls'})
        self.assertNotIn(left, self.service.path.read_bytes().decode('latin1'))

    def test_dispatch_exact_task_keeps_dependencies_and_no_other_claim(self):
        token=self.service.issue('engineering-2','c',allow_dispatch=True)
        state=self.service.use(token,'dispatch','c')
        self.assertEqual((state['state'],state['attempt']),('QUEUED',0))
        answer=local(dialogue.read(self.run/'outbox/a-1.json'),{})
        handle=self.q.submit('a',answer)
        self.assertEqual(self.q.check('a','quality',handle)['status'],'PASS')
        self.assertEqual(self.service.use(token,'dispatch','c')['attempt'],1)
        self.assertEqual(self.q.snapshot()['tasks']['d']['attempt'],0)
        self.assertFalse(self.service.use(token,'view','c')['approval_granted'])

    def test_revocation_and_expiry_persist_after_reopen(self):
        token=self.service.issue('engineering-1','a',allow_dispatch=True,seconds=5)
        self.service.revoke(token)
        reopened=Delegations(self.run,clock=lambda:self.now)
        for action in ('view','dispatch'):
            with self.assertRaisesRegex(ValueError,'revoked'):
                reopened.use(token,action,'a')
        exp=self.service.issue('engineering-1','a',seconds=2)
        self.now=102
        with self.assertRaisesRegex(ValueError,'expired'):
            reopened.use(exp,'view','a')

    def test_concurrent_revocation_commits_and_every_later_use_denied(self):
        token=self.service.issue('engineering-1','a',allow_dispatch=True)
        with ThreadPoolExecutor(4) as pool:
            revoke=pool.submit(self.service.revoke,token)
            revoke.result()
            futures=[pool.submit(self.service.use,token,'view','a') for _ in range(4)]
            for task in futures:
                with self.assertRaises(ValueError):
                    task.result()

    def test_cancelled_and_changed_mission_cannot_use_grant(self):
        token=self.service.issue('engineering-1','a',allow_dispatch=True)
        self.q.cancel()
        with self.assertRaisesRegex(ValueError,'accepted mission'):
            self.service.use(token,'dispatch','a')

    def test_two_isolated_clients_cannot_see_operator_or_sibling_token(self):
        # Real local Linux mount/process isolation, with a trusted owner mediating
        # the requests. This is not a test of distinct host UIDs or a service API.
        from aura import trial_sandbox
        home=self.run.parent
        script="""import json,sys
from pathlib import Path
print(json.dumps(dict(token=Path('capability').read_text(),action=sys.argv[1],task=sys.argv[2],
 database_visible=Path(sys.argv[3]).exists(),sibling_visible=Path(sys.argv[4]).exists())))
"""
        clients={}
        for label,role,task,dispatch_allowed in (
            ('left','engineering-1','a',False),('right','engineering-2','c',True)):
            folder=home/label
            folder.mkdir(mode=0o700)
            token=self.service.issue(role,task,allow_dispatch=dispatch_allowed)
            (folder/'capability').write_text(token)
            (folder/'client.py').write_text(script)
            clients[label]=(folder,token)
        for label,action,task,expected in (
            ('left','view','a',True),('left','view','c',False),
            ('left','dispatch','a',False),('right','view','c',True),
            ('right','view','a',False),('right','dispatch','c',True)):
            with self.subTest(label=label,action=action,task=task):
                folder,token=clients[label]
                sibling=clients['right' if label=='left' else 'left'][0]/'capability'
                status,stdout,stderr=trial_sandbox.run(folder,
                    ['client.py',action,task,str(self.run/'run.db'),str(sibling)])
                self.assertEqual(status,0,stderr)
                request=json.loads(stdout)
                self.assertFalse(request['database_visible'] or request['sibling_visible'])
                self.assertEqual(request['token'],token)
                if expected:
                    outcome=self.service.use(request['token'],request['action'],request['task'])
                    self.assertEqual(outcome['task'],task)
                    self.assertNotIn('ticket',outcome)
                    self.assertFalse(outcome['approval_granted'])
                else:
                    with self.assertRaises(ValueError):
                        self.service.use(request['token'],request['action'],request['task'])
        self.service.revoke(clients['right'][1])
        with self.assertRaises(ValueError):
            self.service.use(clients['right'][1],'view','c')

    def test_private_cli_grants_survive_separate_processes(self):
        import stat
        import subprocess
        import sys
        def cmd(*args):
            return subprocess.run([sys.executable,'-BS','-m','aura.scoped',str(self.run),*map(str,args)],
                                  cwd=ROOT,capture_output=True,text=True,timeout=15)
        a=self.run.parent/'a.token'
        b=self.run.parent/'b.token'
        p=cmd('issue','engineering-1','a','--token-file',a)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertEqual(stat.S_IMODE(a.stat().st_mode),0o600)
        self.assertNotIn(a.read_text(),p.stdout+p.stderr)
        p=cmd('issue','engineering-2','c','--allow-dispatch','--token-file',b)
        self.assertEqual(p.returncode,0,p.stderr)
        self.assertNotIn(b.read_text(),p.stdout+p.stderr)
        self.assertEqual(json.loads(cmd('view','a','--token-file',a).stdout)['task'],'a')
        for args in [('view','c','--token-file',a),('dispatch','a','--token-file',a),
                     ('issue','engineering-1','a','--token-file',a)]:
            p=cmd(*args)
            self.assertEqual(p.returncode,2)
        p=cmd('dispatch','c','--token-file',b)
        self.assertEqual(json.loads(p.stdout)['state'],'QUEUED')
        self.assertEqual(cmd('revoke','--token-file',b).returncode,0)
        self.assertEqual(cmd('view','c','--token-file',b).returncode,2)
