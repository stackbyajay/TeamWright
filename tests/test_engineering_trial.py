"""Local application trial. All responses here come from an isolated test double."""
from contextlib import redirect_stdout
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from unittest import TestCase
from unittest.mock import patch

from aura import conversation, engineering_trial as trial, local_intake, ollama_stream
from tools import local_delivery

GOAL = 'Show a warning when battery drops below 20%. Keep the call connected.'
CONTRACT = 'Show an alert in the status bar.'
PLAN = dict(plan='Read the charge.',verification='Check the limit.')
CODE = dict(implementation='def warn(p): return p < 20',
            tests='class Cases:\n    def test_low(self): assert warn(19)',
            readme='Run the supplied test.')
INFO = dict(model=trial.MODEL,digest=trial.PIN,size=1,ollama='fixture')


class EngineeringTrial(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.home = self.root/'discussion'
        self.posts = []
        self.truncate = False
        self.broken = False
        self.enterContext(patch('pathlib.Path.home', return_value=self.root))
        self.enterContext(patch.object(local_intake,'_metadata',return_value={'models': []}))
        self.info = self.enterContext(patch.object(local_intake,'discover',return_value=INFO))

    def approve(self):
        view = conversation.begin(self.home,GOAL)
        self.assertEqual(view['status'],'AWAITING_CONFIRMATION')
        conversation.reply(self.home,'yes',turn=view['turn'])
        return conversation.confirmed(self.home)

    def endpoint(self):
        outer = self
        class Endpoint(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                raw = self.rfile.read(int(self.headers['Content-Length']))
                body = json.loads(raw)
                outer.posts.append(raw)
                self.send_response(200)
                self.end_headers()
                first = body['format']==trial.PLAN
                cut = first and outer.truncate
                data = PLAN if first else CODE
                if outer.broken:
                    data = dict(approved=True)
                frame = dict(model=trial.MODEL,done=True,done_reason='length' if cut else 'stop',
                             prompt_eval_count=100,eval_count=320 if cut else 32,
                             message=dict(role='assistant',content='unfinished text' if cut else json.dumps(data)))
                self.wfile.write(json.dumps(frame).encode()+b'\n')
        host = ThreadingHTTPServer(('127.0.0.1',0),Endpoint)
        self.addCleanup(host.server_close)
        thread = Thread(target=host.serve_forever,daemon=True)
        thread.start()
        self.addCleanup(thread.join,2)
        self.addCleanup(host.shutdown)
        self.enterContext(patch.object(local_intake,'PORT',host.server_port))

    def test_unconfirmed_request_never_calls_ollama(self):
        conversation.begin(self.home,GOAL)
        with self.assertRaises(ValueError):
            trial.propose(self.home,CONTRACT)
        self.info.assert_not_called()
        self.assertFalse((self.home/'proposal').exists())

    def test_cli_previews_before_discovery_and_rejects_new_terms(self):
        self.approve()
        path=self.root/'contract.txt'
        path.write_text(CONTRACT)
        args=[str(self.home),str(path),'--model',trial.MODEL]
        out=StringIO()
        with redirect_stdout(out):
            local_delivery.main(args)
        pin=json.loads(out.getvalue())['input_sha256']
        with self.assertRaises(ValueError):
            local_delivery.main(args+['--run-once',pin,'--allow-brief'])
        path.write_text('Different task.')
        with self.assertRaises(ValueError):
            local_delivery.main(args+['--run-once',pin])
        self.info.assert_not_called()

    def test_model_identity_must_match(self):
        self.approve()
        self.info.return_value=dict(INFO,digest='f'*64)
        with self.assertRaises(ValueError):
            trial.propose(self.home,CONTRACT)
        with self.assertRaises(ValueError):
            trial.propose(self.home,CONTRACT,model='remote:cloud')
        self.assertFalse((self.home/'proposal').exists())

    def test_distinct_receipts_survive_interrupted_write(self):
        brief=self.approve()
        self.endpoint()
        save=trial.dump
        def interrupted(path,value):
            if path.name=='implementation.json':
                raise OSError('simulated local disk failure')
            save(path,value)
        with patch.object(trial,'dump',side_effect=interrupted), self.assertRaises(OSError):
            trial.propose(self.home,CONTRACT)
        self.assertEqual(len(self.posts),2)
        result=trial.propose(self.home,CONTRACT)
        self.assertEqual(trial.verify_record(result,brief,CONTRACT),CODE)
        self.assertEqual(trial.propose(self.home,CONTRACT),result)
        self.assertEqual(self.posts,[trial.request(brief,CONTRACT),trial.request(brief,CONTRACT,PLAN)])
        folder=self.home/'proposal'
        for name,row in result['stages'].items():
            self.assertEqual(json.loads((folder/(name+'.json')).read_text()),row)
        with self.assertRaises(ValueError):
            trial.propose(self.home,'different contract')
        (folder/'plan.intent').unlink()
        with self.assertRaises(ValueError):
            trial.propose(self.home,CONTRACT)
        self.assertEqual(len(self.posts),2)

    def test_truncated_plan_never_reissued_or_forwarded(self):
        self.truncate=True
        brief=self.approve()
        self.endpoint()
        stopped=trial.propose(self.home,CONTRACT)
        self.assertEqual(set(stopped['stages']),{'plan'})
        self.assertIsNone(trial.verify_record(stopped,brief,CONTRACT))
        self.assertEqual(len(self.posts),1)
        used=trial.propose(self.home,CONTRACT,allow_brief=True)
        self.assertEqual(trial.verify_record(used,brief,CONTRACT),CODE)
        self.assertTrue(used['direct'])
        self.assertEqual(trial.propose(self.home,CONTRACT),used)
        self.assertNotIn(b'unfinished text',self.posts[-1])
        self.assertEqual(len(self.posts),2)

    def test_bad_plan_cannot_approve_or_use_fallback(self):
        self.broken=True
        brief=self.approve()
        self.endpoint()
        row=trial.propose(self.home,CONTRACT,allow_brief=True)
        self.assertEqual(row['stages']['plan']['status'],'INVALID_ANSWER')
        self.assertIsNone(trial.verify_record(row,brief,CONTRACT))
        self.assertEqual(len(self.posts),1)

    def test_replay_refuses_substitution(self):
        brief=self.approve()
        self.endpoint()
        row=trial.propose(self.home,CONTRACT)
        for field,value in [('sha256','1'*64),('dispatched',False),('reason','length'),
                            ('usage',dict(generated=9000,prompt=50,cached=0))]:
            corrupt=deepcopy(row)
            corrupt['stages']['implementation'][field]=value
            with self.assertRaises(ValueError):
                trial.verify_record(corrupt,brief,CONTRACT)
        with self.assertRaises(ValueError):
            trial.verify_record(row,dict(brief,outcome='altered'),CONTRACT)
        with self.assertRaises(ValueError):
            trial.verify_record(row,brief,CONTRACT+' extra')

    def test_response_format_does_not_grant_approval(self):
        body=trial.request(dict(outcome=GOAL),CONTRACT,PLAN,model=trial.LARGE)
        fields=dict(python_source=CODE['implementation'],unittest_source=CODE['tests'],
                    readme_markdown=CODE['readme'])
        self.assertEqual(ollama_stream.validate_answer(body,json.dumps(fields)),fields)
        with self.assertRaises(ValueError):
            ollama_stream.validate_answer(body,json.dumps(dict(fields,approved=True)))
        self.assertEqual(trial.inspect_submission(CODE)['status'],'NEEDS_INDEPENDENT_TESTS')

    def test_no_execution_or_repair_during_inspection(self):
        for field,text in [('implementation','main.py'),('tests','test_delivery.py'),
                           ('implementation','Here is the code:\nprint(42)'),
                           ('tests','import unittest'),('implementation','...')]:
            with self.subTest(field=field,text=text):
                self.assertEqual(trial.inspect_submission(dict(CODE,**{field:text}))['status'],'BLOCKED')
        path=self.root/'unsafe'
        trial.inspect_submission(dict(CODE,implementation=f'x=open({str(path)!r}, "w")'))
        self.assertFalse(path.exists())
        self.assertEqual(trial.inspect_submission(None)['status'],'NO_SUBMISSION')
