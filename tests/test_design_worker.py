"""Use only simulated transport and inspected control sources."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from aura import dialogue, providers
from aura.__main__ import main
from aura.audit import audit
from aura.engineering import ROOT
from aura.manager import dispatch, export
from aura.queue import Queue
from aura.worker import generate

PROJECT=ROOT/'tests/fixtures/summary'


class Worker(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(tempfile.TemporaryDirectory()))/'mission'
        self.queue=Queue(self.path/'run.db')
        dialogue.begin(self.path,PROJECT)
        # Exercise the operator path under mocked provider transport only.
        dialogue.respond(self.path,'yes')

    def call(self, name='a', legacy=False):
        cli=['ollama',str(self.path),name,'--model','local-tiny'] if legacy else [
            'propose',str(self.path),name,'--profile','local','--config',str(ROOT/'aura/profiles.toml')]
        stream=io.StringIO()
        with redirect_stdout(stream):
            main(cli)
        return json.loads(stream.getvalue())

    def emit(self, name, **changes):
        file=next(iter(self.queue.snapshot()['plan']['jobs'][name]['files']))
        source=(PROJECT/'reference'/file).read_text()
        item=dict(done=True,done_reason='stop',model='local-tiny',prompt_eval_count=220,eval_count=92,
                  message=dict(role='assistant',content=json.dumps({file:source})))
        return json.dumps(dict(item,**changes)).encode()

    def prepare(self,name):
        with patch('aura.providers._request',return_value=self.emit(name)) as http:
            log=self.call(name,legacy=True)
        self.assertFalse(log['executed'])
        self.assertEqual(http.call_count,1)
        payload=json.loads(http.call_args.args[3])
        self.assertEqual(payload['options']['num_predict'],1024)
        self.assertEqual(set(json.loads(payload['messages'][1]['content'])),{'brief','files','public_tests'})
        self.assertEqual(log['output_tokens'],92)
        self.assertEqual(log['input_tokens'],220)
        return dialogue.read(self.path/'proposals'/(name+'-1.json'))

    def test_all_three_receipts_review_integration_and_audit(self):
        with self.assertRaises(ValueError):
            self.call('c',True)
        for name in 'abc':
            source=self.prepare(name)
            with self.assertRaises(ValueError):
                self.call(name,True)
            key=self.queue.submit(name,source,worker='provider-'+name)
            self.assertEqual(self.queue.check(name,'quality',key)['status'],'PASS')
            dispatch(self.path)
        self.assertEqual(self.queue.join('quality')['status'],'PASS')
        export(self.path)
        self.assertEqual(audit(PROJECT,self.path,rerun=True)['rerun'],'PASS')
        path=self.path/'receipts/a-1.json'
        path.write_text(json.dumps(dict(dialogue.read(path),max_output=8192)))
        with self.assertRaisesRegex(ValueError,'approved limits'):
            audit(PROJECT,self.path)

    def test_reserved_worker_label_refused_before_pickup(self):
        task=self.queue.snapshot()['tasks']['b']
        with self.assertRaisesRegex(ValueError,'reserved provider'):
            self.queue.pickup('b',task['builder'],task['ticket'],'provider-b')
        self.assertNotIn('worker',self.queue.snapshot()['tasks']['b'])
        self.queue.pickup('b',task['builder'],task['ticket'],'manual-b')

    def test_reject_modified_code_or_receipt(self):
        proposal=self.prepare('a')
        changed={k:v+'\n' for k,v in proposal['files'].items()}
        with self.assertRaisesRegex(ValueError,'provider proposal'):
            self.queue.submit('a',dict(proposal,files=changed),worker='provider-a')
        record=self.path/'receipts/a-1.json'
        record.write_text(json.dumps(dict(dialogue.read(record),task='b')))
        with self.assertRaisesRegex(ValueError,'provider proposal'):
            self.queue.submit('a',proposal,worker='provider-a')
        self.assertEqual(self.queue.snapshot()['tasks']['a']['state'],'BUILDING')

    def test_receipt_must_name_the_same_local_model(self):
        source=self.prepare('b')
        path=self.path/'receipts/b-1.json'
        original=dialogue.read(path)
        for label in ('different-model',None,''):
            path.write_text(json.dumps(dict(original,reported_model=label)))
            with self.assertRaisesRegex(ValueError,'unexpected Ollama'):
                self.queue.submit('b',source,worker='provider-b')
        path.write_text(json.dumps(dict(original,reported_model=original['requested_model']+':latest')))
        self.queue.submit('b',source,worker='provider-b')

    def test_invalid_reply_cannot_spend_twice_on_either_route(self):
        config=dict(kind='ollama',model='local-tiny',max_tokens=4096,timeout=900)
        with patch('aura.profiles.selected',return_value=('test',config)), \
             patch('aura.providers.propose',side_effect=ValueError('invalid output')) as mock:
            for name,legacy in [('a',False),('b',True)]:
                for _ in range(2):
                    with self.assertRaises(ValueError):
                        self.call(name,legacy)
                used=mock.call_args.args[1]
                self.assertEqual((used['max_tokens'],used['timeout']),(1024,600))
        self.assertEqual(mock.call_count,2)
        self.assertEqual(self.queue.snapshot()['state'],'BLOCKED')
        self.assertEqual(self.queue.snapshot()['tasks']['c']['attempt'],0)

    def test_incomplete_or_excess_response(self):
        for name,changes in [('a',dict(done_reason='length')),('b',dict(eval_count=1025))]:
            with patch('aura.providers._request',return_value=self.emit(name,**changes)):
                with self.assertRaises(ValueError):
                    self.call(name,True)
            self.assertFalse((self.path/'proposals'/(name+'-1.json')).exists())
            self.assertEqual(self.queue.snapshot()['tasks'][name]['state'],'BLOCKED')

    def test_transport_timeout_and_deadline(self):
        for name,effect in [('a',TimeoutError()),('b',lambda:time.sleep(2))]:
            cfg=dict(kind='ollama',model='local-tiny',timeout=0.1,max_tokens=99)
            with patch('aura.profiles.selected',return_value=('test',cfg)), \
                 patch('aura.providers.http.client.HTTPConnection') as client:
                client.return_value.connect.side_effect=effect
                with self.assertRaises(providers.ProviderTimeout):
                    self.call(name)
            receipt=dialogue.read(self.path/'receipts'/(name+'-1.json'))
            self.assertEqual(receipt['status'],'TIMEOUT')
            self.assertEqual(receipt['max_output'],99)

    def test_repeated_attempt_uses_one_pickup(self):
        original=self.queue.snapshot()
        dst=self.path/'proposals/a-1.json'
        with patch('aura.providers._request',return_value=self.emit('a')) as call:
            config=dict(kind='ollama',model='local-tiny')
            generate(self.queue,original,'a',config,dst)
            with self.assertRaises(ValueError):
                generate(self.queue,original,'a',config,dst)
        self.assertEqual(call.call_count,1)

    def test_local_cpu_limit_is_passed_through(self):
        config=dict(kind='ollama',model='local-tiny',num_thread=1,max_tokens=1024)
        with patch('aura.profiles.selected',return_value=('test',config)), \
             patch('aura.providers._request',return_value=self.emit('a')) as http:
            self.call('a')
        self.assertEqual(json.loads(http.call_args.args[3])['options'],
                         dict(temperature=0,num_thread=1,num_predict=1024))
        for changes in (dict(num_thread=True),dict(num_thread=0),dict(kind='openai')):
            with self.assertRaises(ValueError):
                providers.validate(dict(config,**changes))

    def test_content_using_ollama_metric_name(self):
        msg={'role':'assistant','content':json.dumps({'build_log.py':'eval_count = 4\n'})}
        with patch('aura.providers._request',return_value=self.emit('a',message=msg)):
            self.assertEqual(self.call('a',True)['status'],'AWAITING_INSPECTION')

    def test_concurrent_recovery_and_expiration(self):
        packet=self.path/'outbox/a-1.json'
        original=packet.read_bytes()
        packet.unlink()
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _:dispatch(self.path),range(8)))
        self.assertEqual(packet.read_bytes(),original)
        self.assertEqual([e['action'] for e in self.queue.snapshot()['events']].count('CLAIM'),2)
        with patch('aura.providers.propose',side_effect=providers.ProviderTimeout('stopped')):
            with self.assertRaises(providers.ProviderTimeout):
                self.call('a',True)
        self.assertEqual(self.queue.snapshot()['tasks']['b']['state'],'BUILDING')
        self.assertEqual(self.queue.snapshot()['tasks']['c']['state'],'QUEUED')
