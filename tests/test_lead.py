import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stdout
from shutil import copytree
from unittest.mock import patch

from aura.__main__ import main
from aura.engineering import ROOT
from aura.lead import review
from aura.providers import lead
from tests.test_providers import fixture


SAMPLE = ROOT/'docs/lead-example.json'
GOAL = 'Fix sizing and period arithmetic in this PCM capture.'
ASK = dict(outcome='Correct transfer sizing.', questions={'layout':dict(ask='Which sample format?')})


def callback(packet, profile):
    assert packet['files']=={'plan.json':'{}'} and not packet['public_tests']
    return dict(ticket=packet['ticket'],files={'plan.json':json.dumps(ASK)})


class Lead(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)/'draft'
        self.config = Path(tmp.name)/'provider.toml'
        self.plan = json.loads(SAMPLE.read_text())

    def request(self,*args):
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['brief',GOAL,*map(str,args)]),0)
        return json.loads(out.getvalue())

    def test_interview_is_offline(self):
        with patch('aura.providers.lead') as model:
            result = self.request('--write',self.folder)
            self.assertEqual(result['goal'],GOAL)
            self.assertEqual(result['status'],'NEEDS_INPUT')
            self.assertFalse(self.folder.exists())
            self.assertFalse(result['dispatched'])
            model.assert_not_called()

    def test_written_draft_needs_review(self):
        result = self.request('--draft',SAMPLE,'--write',self.folder,'--budget',20,'--cap',1)
        self.assertEqual(result['status'],'DRAFT')
        self.assertEqual(result['preview']['staffing']['engineers'],2)
        self.assertEqual(result['preview']['staffing']['reviewers'],1)
        self.assertFalse(any(self.folder.rglob('*.py')))
        with self.assertRaises(ValueError):
            self.request('--draft',SAMPLE,'--write',self.folder)
        for sub in ('base','public','private'):
            copytree(ROOT/'examples/pcm'/sub,self.folder/sub)
        out=io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(main(['scope',str(self.folder)]),0)
        scoped=json.loads(out.getvalue())
        self.assertEqual(scoped['status'],'AWAITING_CONFIRMATION')
        self.assertEqual(scoped['high'],result['preview']['high'])
        self.assertEqual(scoped['budget_minutes'],20)
        self.assertEqual(scoped['staffing']['cap'],1)

    def test_profile_required(self):
        with self.assertRaises(ValueError):
            self.request('--model','my-model')

    def test_bad_draft(self):
        for key,bad in [('needs',['period']),('needs',['bad']),('id','size'),('module','pcm_size'),
                        ('module','sys'),('module','class'),('module','test_pcm_size'),('module','../other'),
                        ('minutes',[7,5]),('brief','')]:
            draft=json.loads(SAMPLE.read_text())
            draft['tasks'][1][key]=bad
            with self.subTest(key=key), self.assertRaises(ValueError):
                review(GOAL,draft,2,None)
        for d in (dict(self.plan,approval='automatic'),dict(self.plan,tasks=[]),
                  dict(self.plan,answers={'layout':'s16'}),dict(ASK,questions={})):
            with self.assertRaises(ValueError):
                review(GOAL,d,2,None)

    def test_question_only(self):
        self.config.write_text(json.dumps(ASK))
        result=self.request('--draft',self.config,'--write',self.folder)
        self.assertEqual(result['questions'],ASK['questions'])
        self.assertNotIn('preview',result)
        self.assertFalse(self.folder.exists())

    def test_three_transports(self):
        for kind in ('ollama','openai','anthropic'):
            text=json.dumps(self.plan)
            msg=dict(role='assistant',content=text)
            payload={'ollama':dict(message=msg,done=True),
                     'openai':dict(choices=[dict(finish_reason='stop',message=msg)]),
                     'anthropic':dict(role='assistant',stop_reason='end_turn',
                                      content=[dict(type='text',text=text)])}[kind]
            payload['model']='local-pilot'
            with self.subTest(kind=kind), fixture(payload) as (url,reqs),patch.dict(os.environ,{'KEY':'fake-test-value'}):
                self.config.write_text(f'''[profiles.lead]
kind="{kind}"
model="local-pilot"
endpoint="{url}"
key_env="KEY"
''')
                result=self.request('--profile','lead','--config',self.config)
                self.assertEqual(result['source']['reported_model'],'local-pilot')
                self.assertEqual(result['status'],'DRAFT')
                self.assertFalse(result['dispatched'])
                self.assertEqual(len(reqs),1)
                data=json.loads(reqs[0][2])
                self.assertEqual(data['messages'][-1]['content'],GOAL)
                self.assertNotIn('fake-test-value',str(result))
                self.assertNotIn('test_integrated.py',str(data))

    def test_custom(self):
        result,model=lead(GOAL,'scope',dict(kind='custom',adapter=__name__+':callback',model='advisory'))
        self.assertEqual(result,ASK)
        self.assertIsNone(model)

    def test_duplicate_field(self):
        self.config.write_text('{"outcome":"a","outcome":"b","questions":{}}')
        with self.assertRaisesRegex(ValueError,'duplicate'):
            self.request('--draft',self.config)
