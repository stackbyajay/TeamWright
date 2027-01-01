from contextlib import redirect_stdout
from io import StringIO
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura import profiles
from aura.__main__ import main
from aura.engineering import ROOT
from aura.dialogue import respond
from aura.manager import dispatch, initialise
from aura.queue import Queue


class ProfileCommands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.cfg = self.root/'settings.toml'
        self.run = self.root/'run'
        self.enterContext(patch.dict(os.environ,{'AURA_CONFIG':str(self.cfg),'AURA_PROFILE':'local'}))
        self.enterContext(redirect_stdout(StringIO()))
        main(['init-config'])

    def test_preserve_config(self):
        before = self.cfg.read_bytes()
        with self.assertRaises(FileExistsError):
            main(['init-config'])
        self.assertEqual(self.cfg.read_bytes(),before)

    def test_invalid_toml_no_echo(self):
        self.cfg.write_text('irrelevant=do-not-echo')
        with self.assertRaises(ValueError) as err:
            profiles.selected()
        self.assertNotIn('do-not-echo',str(err.exception))

    def test_selection_order(self):
        os.environ.pop('AURA_PROFILE')
        self.assertEqual(profiles.selected()[0],'local')
        os.environ['AURA_PROFILE']='anthropic'
        self.assertEqual(profiles.selected(model='chosen')[0],'anthropic')
        key,p = profiles.selected(name='openai',model='another')
        self.assertEqual((key,p['model']),('openai','another'))
        with self.assertRaises(ValueError):
            profiles.selected(name='missing')

    def test_dry_doctor(self):
        with patch('aura.providers.propose') as client:
            self.assertEqual(main(['doctor']),0)
            with patch.dict(os.environ,{'ANTHROPIC_API_KEY':''}):
                self.assertEqual(main(['doctor','--profile','anthropic','--model','chosen']),2)
            with patch.dict(os.environ,{'ANTHROPIC_API_KEY':'test-placeholder'}):
                out=StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(['doctor','--profile','anthropic','--model','chosen']),0)
                self.assertNotIn('test-placeholder',out.getvalue())
                self.assertEqual(json.loads(out.getvalue())['model_execution'],'NOT_TESTED')
            client.assert_not_called()

    def test_cli_proposal_only(self):
        initialise(self.run,ROOT/'examples/pcm')
        respond(self.run,'yes')
        dispatch(self.run)
        def response(packet,params,*,receipt):
            self.assertEqual(params['model'],'my-model')
            self.assertNotIn('private',packet)
            return {'ticket':packet['ticket'],'files':{'pcm_size.py':'pass'}}
        with patch('aura.providers.propose',side_effect=response):
            self.assertEqual(main(['propose',str(self.run),'size','--model','my-model']),0)
        self.assertTrue((self.run/'proposals/size-1.json').is_file())
        self.assertEqual(Queue(self.run/'run.db').snapshot()['tasks']['size']['state'],'BUILDING')

    def test_late_model_result(self):
        initialise(self.run,ROOT/'examples/pcm')
        respond(self.run,'yes')
        dispatch(self.run)
        def late(packet,params,*,receipt):
            Queue(self.run/'run.db').cancel()
            return {'ticket':packet['ticket'],'files':{'pcm_size.py':'pass'}}
        with patch('aura.providers.propose',side_effect=late), self.assertRaisesRegex(ValueError,'expired'):
            main(['propose',str(self.run),'size'])
        self.assertFalse((self.run/'proposals/size-1.json').exists())

    def test_blank_selection_does_not_fall_back(self):
        with self.assertRaises(ValueError):
            profiles.selected(name='')
        os.environ['AURA_PROFILE']=''
        with self.assertRaises(ValueError):
            profiles.selected()

    def test_template_is_not_a_valid_model(self):
        for name in ('anthropic','openai','compatible'):
            with self.assertRaisesRegex(ValueError, 'model'):
                profiles.selected(name=name)
        self.assertEqual(profiles.doctor(name='local',model='mine')['model'],'mine')

    def test_all_three_cli_protocols(self):
        from tests.test_providers import fixture
        from contextlib import ExitStack
        for kind in ('ollama','openai','anthropic'):
            with self.subTest(kind=kind), ExitStack() as ctx:
                folder=self.root/kind
                initialise(folder,ROOT/'examples/pcm')
                respond(folder,'yes')
                dispatch(folder)
                content=json.dumps({'pcm_size.py':'def f(): return 1'})
                message=dict(role='assistant',content=content)
                payload={'ollama':dict(done=True,message=message),
                         'openai':dict(choices=[dict(finish_reason='stop',message=message)]),
                         'anthropic':dict(stop_reason='end_turn',role='assistant',
                                          content=[dict(type='text',text=content)])}[kind]
                payload['model']='test-engine'
                url, requests=ctx.enter_context(fixture(payload))
                ctx.enter_context(patch.dict(os.environ,{'DUMMY_TEST_KEY':'fixture-123'}))
                self.cfg.write_text(f"""default="pilot"
[profiles.pilot]
kind="{kind}"
endpoint="{url}"
model="test-engine"
key_env="DUMMY_TEST_KEY"
""")
                out=StringIO()
                with redirect_stdout(out):
                    self.assertEqual(main(['propose',str(folder),'size','--profile','pilot']),0)
                self.assertEqual(len(requests),1)
                self.assertEqual(json.loads(out.getvalue())['model_identity'],'MATCH')
                self.assertNotIn('fixture-123',out.getvalue())
                self.assertNotIn('private',requests[0][2].decode())
                self.assertEqual(Queue(folder/'run.db').snapshot()['tasks']['size']['state'],'BUILDING')
