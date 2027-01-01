from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.audit import audit
from aura.dialogue import begin, current, respond
from aura.engineering import ROOT
from aura.queue import Queue
from tests.test_providers import fixture


def reply(**values):
    fields = dict(restatement='Stop recovery at the first missing packet and use one worker at a time.',
                  answers={'max_gap':'0'},cap=1,question=None)
    return dict(done=True,model='local',message=dict(role='assistant',content=json.dumps(fields|values)))


class Clarify(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.run = Path(tmp.name)/'run'
        self.db = self.run/'run.db'
        begin(self.run,ROOT/'examples/capture_recovery',answers={'max_gap':'2'})

    def apply(self, content, message='Please stop on any loss and do one job at a time'):
        with fixture(content) as (url, requests):
            profile = dict(kind='ollama',model='local',endpoint=url)
            result = respond(self.run,message,profile=profile)
            self.assertEqual(len(requests),1)
            self.assertNotIn('private/test',str(requests))
            self.assertNotIn('def restore(',str(requests))
            self.assertFalse(self.db.exists())
            return result

    def test_model_restatement_needs_yes(self):
        result = self.apply(reply())
        self.assertEqual(result['status'],'AWAITING_CONFIRMATION')
        self.assertEqual(result['answers'],{'max_gap':'0'})
        self.assertEqual(result['staffing']['cap'],1)
        self.assertEqual(result['high']['elapsed_minutes'],24)
        locked = respond(self.run,'YES')['scope']
        self.assertEqual(locked['agreement']['turns'][-1]['source']['reported_model'],'local')
        self.assertEqual(locked['restatement'],result['restatement'])
        self.assertEqual(locked['approval'],'explicit')

    def test_question_keeps_loop_open(self):
        result = self.apply(reply(question='How many workers should run at once?',cap=None))
        self.assertEqual(result['status'],'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            respond(self.run,'yes')
        self.apply(reply(),'One at a time please')
        self.assertEqual(respond(self.run,'yes')['scope']['staffing']['cap'],1)

    def test_rejected_response_revokes_old_readiness(self):
        for bad in [reply(cap=5), reply(approval='yes'), reply(answers={'max_gap':'99'}),
                    reply(answers={'new_user':'ok'}), reply(question=''),{'error':'unreachable'}]:
            with self.assertRaises(ValueError):
                self.apply(bad)
            self.assertEqual(current(self.run)['status'],'NEEDS_REVISION')
            with self.assertRaises(ValueError):
                respond(self.run,'yes')
        self.assertFalse(self.db.exists())

    def test_no_or_yes_never_forwarded(self):
        with patch('aura.lead.clarify') as model:
            self.assertEqual(respond(self.run,'no',profile={})['status'],'NEEDS_REVISION')
            respond(self.run,'Keep the original plan.',revise=True)
            respond(self.run,'yes',profile={})
            model.assert_not_called()

    def test_concurrent_confirmation(self):
        def confirm(_):
            try:
                return respond(self.run,'yes')['scope']['approval']
            except ValueError:
                return 'closed'
        with ThreadPoolExecutor(3) as pool:
            outcomes=list(pool.map(confirm,range(3)))
        self.assertEqual(outcomes.count('explicit'),1)
        self.assertEqual(outcomes.count('closed'),2)
        self.assertEqual(len(list((self.run/'outbox').glob('*.json'))),2)

    def test_changed_lock_invalidates_status(self):
        respond(self.run,'yes')
        lock = self.run/'requirements.json'
        scope=json.loads(lock.read_text())
        scope['answers']['max_gap']='0'
        lock.write_text(json.dumps(scope))
        with self.assertRaisesRegex(ValueError,'requirements record changed'):
            Queue(self.db).snapshot()

    def test_locked_audio_evidence(self):
        result=audit(ROOT/'examples/capture_recovery',ROOT/'evidence/capture_revalidated')
        self.assertEqual(result['scope'],'CHECKED')
        self.assertEqual(result['test_methods'],34)

    def test_unconfirmed_queue_fails(self):
        from aura.intake import prepare
        plan,_=prepare(ROOT/'examples/capture_recovery')
        with self.assertRaisesRegex(ValueError,'confirm'):
            Queue(self.db).create(plan)
        self.assertFalse(self.db.exists())

    def test_config_error_preserves_feedback(self):
        from aura.__main__ import main
        with self.assertRaisesRegex(ValueError,'configuration'):
            main(['reply',str(self.run),'Use only one builder','--profile','local',
                  '--config',str(self.run/'none.toml')])
        self.assertEqual(current(self.run)['feedback'],'Use only one builder')
        with self.assertRaises(ValueError):
            respond(self.run,'yes')
        self.assertFalse(self.db.exists())

    def test_reworded_question_drops_old_lead_note(self):
        from shutil import copytree
        project=copytree(ROOT/'examples/capture_recovery',self.run/'copy')
        run=self.run/'new'
        begin(run,project)
        respond(run,'Allow two missing packets.',revise=True,answers={'max_gap':'2'})
        path=project/'scope.json'
        data=json.loads(path.read_text())
        data['questions']['max_gap']['ask']='Which new maximum number of losses?'
        path.write_text(json.dumps(data))
        self.assertEqual(respond(run,'yes')['status'],'NEEDS_INPUT')
        shown=respond(run,'1')
        self.assertEqual(shown['answers'],{'max_gap':'1'})
        self.assertNotIn('Allow two missing packets.',shown.values())

    def test_partial_form_does_not_apply_model_answer(self):
        from shutil import copytree
        project=copytree(ROOT/'examples/capture_recovery',self.run/'copy')
        run=self.run/'new'
        path=project/'scope.json'
        data=json.loads(path.read_text())
        del data['acceptance']
        path.write_text(json.dumps(data))
        begin(run,project)
        data['questions']['max_gap']['ask']='Which changed decision?'
        path.write_text(json.dumps(data))
        with fixture(reply()) as (url,reqs):
            profile=dict(kind='ollama',model='local',endpoint=url)
            result=respond(run,'No loss',profile=profile)
            self.assertFalse(result['answers'])
            self.assertIn('changed',result['questions']['decisions.max_gap']['ask'])
