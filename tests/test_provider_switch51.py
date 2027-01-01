"""Exercise real serializers and isolated local history with simulated HTTP peers only."""
import json
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import dialogue, knowledge, manager, onboarding, providers, resource, routing, worker, workforce
from aura.queue import Queue


SOURCE = Path(__file__).parent / 'fixtures' / 'summary'
BRIEF = ['Use a stable ledger.', 'Count passing builds only.']
QUESTION = 'Which builds count?'
APPLICATION = dict(kind='application', question='How many count?',
                   input='pass,fail,pass', answer='2')
FAKE = 'test-only-placeholder'


class ProviderSwitch(unittest.TestCase):
    def respond(self, method, path, data, headers):
        body = json.loads(data)
        messages = body['messages']
        self.assertEqual((method, path, body['model'], body['stream']),
                         ('POST', self.path, self.config['model'], False))
        for excluded in ('Private note.', 'Other project.', 'Unpublished source.', FAKE):
            self.assertNotIn(excluded, str(body))
        request = json.loads(messages[-1]['content'])
        if 'knowledge' in request:
            self.assertEqual(request, dict(knowledge=self.brief, questions=[
                QUESTION, 'How many count? Input: pass,fail,pass']))
            answer = dict(answers=['passing','2'])
        else:
            self.assertEqual(set(request), {'brief', 'files', 'public_tests'})
            for fact in self.brief:
                self.assertIn(fact, request['brief'])
            self.assertNotIn(QUESTION, str(body))
            name, = request['files']
            test = SOURCE/'public'/('test_'+name)
            self.assertEqual(request['public_tests'], {test.name: test.read_text()})
            answer = {name: (SOURCE/'reference'/name).read_text()}
        reply = dict(model=body['model'])
        message = dict(role='assistant', content=json.dumps(answer))
        if self.kind == 'anthropic':
            self.assertTrue(body['system'])
            self.assertEqual(headers['anthropic-version'], '2023-06-01')
            self.assertEqual([m['role'] for m in messages], ['user'])
            self.assertEqual((headers['x-api-key'], body['max_tokens']), (FAKE, 256))
            self.assertNotIn('Authorization', headers)
            reply.update(role='assistant', stop_reason='end_turn',
                         content=[dict(type='text', text=message['content'])])
        else:
            self.assertEqual([m['role'] for m in messages], ['system', 'user'])
            if self.kind == 'openai':
                self.assertEqual((headers['Authorization'], body['max_completion_tokens']),
                                 ('Bearer '+FAKE, 256))
                reply.update(choices=[dict(message=message, finish_reason='stop')])
            else:
                self.assertEqual(body['options']['num_predict'], 256)
                self.assertEqual(set(headers), {'Content-Type'})
                reply.update(done=True, message=message)
        self.response.read.return_value = json.dumps(reply).encode()

    def test_public_brief_moves_but_skill_records_and_induction_do_not(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        store = root/'workforce.sqlite'
        self.enterContext(patch.dict(os.environ, AURA_WORKFORCE=str(store), MOCK_KEY_51=FAKE))
        self.enterContext(patch.object(resource, '_directory', return_value=root))
        http = self.enterContext(patch.object(providers.http.client, 'HTTPConnection'))
        https = self.enterContext(patch.object(providers.http.client, 'HTTPSConnection'))
        workforce.create(store)
        with workforce.connection(store, write=True) as db:
            for scope, key, value, visibility in [
                ('*','ledger',BRIEF[0],'public'), ('builds','policy',BRIEF[1],'public'),
                ('builds','history','Private note.','private'), ('other','policy','Other project.','public')]:
                note = knowledge.propose(db,scope,key,'decision',value,author='author',
                                         source='Unpublished source.',visibility=visibility)
                knowledge.review(db,note['id'],'reviewer')
        previous, prior, proofs = None, None, set()
        for epoch,(kind,client,host,path) in enumerate([
            ('ollama',http,'127.0.0.1','/api/chat'), ('openai',https,'api.openai.com','/v1/chat/completions'),
            ('anthropic',https,'api.anthropic.com','/v1/messages')],1):
            self.kind, self.path = kind, path
            self.config = dict(kind=kind,model='synthetic-'+kind,max_tokens=256)
            if kind != 'ollama':
                self.config['key_env'] = 'MOCK_KEY_51'
            peer = client.return_value
            peer.reset_mock()
            peer.sock.getpeername.return_value = ('127.0.0.1',11434)
            peer.request.side_effect = self.respond
            self.response = peer.getresponse.return_value.__enter__.return_value
            self.response.status, self.response.length = 200, None
            with workforce.connection(store,write=True) as db:
                if epoch==1:
                    self.brief = BRIEF
                    entry = workforce.enrol(db,'builds','eva',routing.describe(self.config,['counting']),
                                            role='specialist')
                else:
                    text = f'Recheck the inclusive threshold after cycle {epoch-1}.'
                    self.brief = BRIEF+[text]
                    note = knowledge.propose(db,'builds','transfer','handoff',text,author='eva',
                                             employee_id='eva',epoch=epoch-1,prior=prior,
                                             source='Unpublished source.')
                    prior = note['id']
                    knowledge.review(db,prior,'reviewer')
                    entry = workforce.switch(db,'builds','eva',self.config,previous=previous,
                                             handoff_id=prior,trial_skills=['counting'])
                    self.assertEqual(entry['transition']['handoff_id'],prior)
                onboarding.exam(db,'builds',[dict(question=QUESTION,answer='passing'),APPLICATION],
                                author='trainer',reviewer='reviewer')
                self.assertEqual((entry['role'],entry['epoch']),('specialist',epoch))
                self.assertIsNone(onboarding.ready(db,'builds','eva'))
                previous = entry['id']
            result = onboarding.check(store,'builds','eva',self.config,approved=True)
            self.assertEqual(result['status'],'PASS')
            self.assertEqual(result['identity']['binding'],previous)
            self.assertNotIn(result['id'],proofs)
            proofs.add(result['id'])
            project = shutil.copytree(SOURCE,root/kind/'project')
            run = project.parent/'run'
            spec = dialogue.read(project/'design.json')
            spec['routing'] = dict(needs={c['module']: ['counting'] for c in spec['contracts']})
            with workforce.connection(store) as db:
                plan = workforce.prepare(db,'builds',spec)
            self.assertEqual(plan['routing']['records'],[])
            (project/'design.json').write_text(json.dumps(plan))
            self.assertEqual(dialogue.begin(run,project)['status'],'AWAITING_CONFIRMATION')
            dialogue.respond(run,'yes')
            q = Queue(run/'run.db')
            for task in ('abc' if epoch==1 else 'a'):
                manager.dispatch(run)
                self.assertEqual(worker.assigned(q.snapshot(),task)['mode'],'TRIAL')
                dest = run/'proposals'/(task+'-1.json')
                worker.generate(q,q.snapshot(),task,self.config,dest,profile='eva')
                self.assertEqual(client.call_args.args[0],host)
                if epoch==1:
                    handle = q.submit(task,dialogue.read(dest),worker='provider-'+task)
                    self.assertEqual(q.check(task,'quality',handle)['status'],'PASS')
            self.assertEqual(peer.request.call_count,4 if epoch==1 else 2)
            if epoch==1:
                self.assertEqual(q.join('quality')['status'],'PASS')
                manager.export(run)
                workforce.certify(store,project,run,trusted=True)
                with workforce.connection(store) as db:
                    self.assertEqual(len(workforce.prepare(db,'builds',spec)['routing']['records']),3)
            else:
                q.cancel()
