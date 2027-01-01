"""Adversarial controls for local coaching on public teaching fixtures."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import json
import tempfile
import threading
import unittest
from unittest.mock import patch

from aura import coaching, dialogue, worker
from aura.audit import audit
from aura.manager import dispatch, export, follow
from aura.progress import progress
from aura.queue import Queue

PROJECT = Path(__file__).parent/'fixtures/summary'
PROFILE = dict(kind='custom', model='fixture', adapter='tests.test_coaching:script')
STEPS = [dict(do='Handle blank records consistently.', check=1),
         dict(do='Verify only successful records are counted.', check=1)]
ASK = dict(action='ask',message='Do empty records count as passes?',steps=[])
GUIDE = dict(action='guide',message='Use the agreed counting contract.',steps=STEPS)


def script(packet, profile):
    context = json.loads(packet['brief'])
    if 'ask' in context['allowed_actions'] and profile['model']=='ask':
        row = ASK
    elif 'assess' in context['allowed_actions']:
        row = dict(action='assess',message='Wait for the assigned engineer.',steps=[])
    elif 'correct' in context['allowed_actions']:
        row = dict(GUIDE,action='correct')
    else:
        row = GUIDE
    return dict(ticket=packet['ticket'], files={'plan.json':json.dumps(row)})


class Coach(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))/'run'
        dialogue.begin(self.root,PROJECT)
        dialogue.respond(self.root,'yes',fixture=True)
        self.queue = Queue(self.root/'run.db')

    def call(self, model='fixture', task='a', manager='engineering'):
        return coaching.coach(self.root,manager,task,dict(PROFILE,model=model))

    def claim(self):
        ticket = self.queue.snapshot()['tasks']['a']['ticket']
        return self.queue.pickup('a','engineer-a',ticket,'operator-a')

    def proposal(self, name):
        job = dialogue.read(self.root/'outbox'/f'{name}-1.json')
        module, = job['files']
        return dict(ticket=job['ticket'],files={module:(PROJECT/'reference'/module).read_text()})

    def test_question_stops_only_one_assignment(self):
        question = self.call('ask')
        with self.assertRaises(ValueError):
            self.claim()
        with self.assertRaises(ValueError):
            self.queue.submit('a',self.proposal('a'))
        self.assertEqual(next(follow(self.root))['tasks']['a']['stage'],'AWAITING_ANSWER')
        self.queue.submit('b',self.proposal('b'))
        for who, ref in [('engineer-a','wrong'), ('engineer-b',question['ref'])]:
            with self.assertRaises(ValueError):
                coaching.answer(self.root,'a',ref,'No.',who)
        coaching.answer(self.root,'a',question['ref'],'No.','engineer-a')
        with self.assertRaises(ValueError):
            coaching.answer(self.root,'a',question['ref'],'Yes.','engineer-a')
        self.assertEqual(self.call()['decision'],GUIDE)
        self.assertEqual(progress(self.root)['tasks']['a']['stage'],'AWAITING_PICKUP')

    def test_cross_team_and_simulated_consent_cannot_spend(self):
        start = self.queue.snapshot()
        with patch('aura.coaching_model.advise') as model:
            for who in ('quality','chief','programme','engineer-a'):
                with self.assertRaises(ValueError):
                    self.call(manager=who)
            with self.assertRaises(ValueError):
                self.call(task='c')
            with self.assertRaises(ValueError):
                coaching.coach(self.root,'engineering','a',dict(kind='ollama',model='test'))
            model.assert_not_called()
        self.assertEqual(self.queue.snapshot(),start)

    def test_invalid_decision_is_consumed_without_worker_loss(self):
        with patch('aura.providers.lead',return_value=(dict(GUIDE, approved=True),None)) as call:
            with self.assertRaises(ValueError):
                self.call()
            with self.assertRaises(ValueError):
                self.call()
            call.assert_called_once()
        self.claim()
        self.assertEqual(self.call()['decision']['action'],'assess')
        self.assertEqual(self.queue.snapshot()['tasks']['a']['attempt'],1)

    def test_concurrent_duplicate_cannot_reissue_or_overrule_pickup(self):
        started, release = threading.Event(), threading.Event()
        def slow(*_):
            started.set()
            release.wait(6)
            return GUIDE, {}
        with patch('aura.coaching_model.advise', side_effect=slow) as model, ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.call)
            try:
                self.assertTrue(started.wait(4))
                with self.assertRaises(ValueError):
                    self.call()
                self.claim()
            finally:
                release.set()
            with self.assertRaises(ValueError):
                future.result()
            model.assert_called_once()
        self.assertEqual(self.queue.snapshot()['tasks']['a']['worker'],'operator-a')

    def test_cancellation_rejects_late_model(self):
        def stop(*_):
            self.queue.cancel()
            return GUIDE, {}
        with patch('aura.coaching_model.advise',side_effect=stop):
            with self.assertRaises(ValueError):
                self.call()
        self.assertEqual(self.queue.snapshot()['state'],'CANCELLED')

    def test_raw_reviewer_comment_never_becomes_manager_input(self):
        key=self.queue.submit('a',self.proposal('a'))
        self.queue.request_changes('a','quality',key,'private feedback canary')
        self.queue.submit('b',self.proposal('b'))
        handle=progress(self.root)['tasks']['b']['review_handle']
        self.queue.request_changes('b','quality',handle,'private other team')
        with patch('aura.providers.lead',return_value=(dict(GUIDE,action='correct'),None)) as provider:
            report = self.call()
            request = provider.call_args.args[0]
            self.assertNotIn('private',request)
            self.assertNotIn('ticket',request)
            self.assertNotIn('def ',request)
        item=coaching.correction_for(self.queue.snapshot(),report['ref'])
        self.assertEqual(item['task'],'a')
        self.assertEqual(self.queue.snapshot()['state'],'BLOCKED')
        with self.assertRaises(ValueError):
            coaching.correction_for(self.queue.snapshot(),'unknown')

    def test_guide_requires_delivery_before_manual_submission(self):
        row = self.call()
        with self.assertRaises(ValueError):
            self.queue.submit('a',self.proposal('a'))
        self.assertEqual(row['ref'], self.claim()['guide_ref'])
        self.queue.submit('a',self.proposal('a'),worker='operator-a')

    def test_clarification_cannot_disappear_from_export(self):
        question = self.call('ask')
        coaching.answer(self.root,'a',question['ref'],'No.','engineer-a')
        claim = self.claim()
        self.assertEqual(claim['guidance']['clarification'],dict(question=ASK['message'],answer='No.'))
        for name in 'abc':
            dispatch(self.root)
            handle = self.queue.submit(name,self.proposal(name), worker='operator-a' if name=='a' else None)
            if name == 'a':
                self.call()
            self.assertEqual(self.queue.check(name,'quality',handle)['status'],'PASS')
        self.queue.join('quality')
        export(self.root)
        self.assertEqual(audit(PROJECT,self.root)['consistency'],'PASS')
        path = self.root/'evidence.json'
        original = path.read_text()
        for drop in ['answer','assessment','all']:
            saved = json.loads(original)
            if drop == 'all':
                del saved['coaching']
            else:
                del saved['coaching']['a'][drop]
            path.write_text(json.dumps(saved))
            with self.subTest(drop=drop), self.assertRaises(ValueError):
                audit(PROJECT,self.root)

    def test_receipt_publication_supersedes_assessment(self):
        self.claim()
        observed = []
        def publish(context, profile):
            observed.append(context['progress'].get('artifact_stage'))
            path = self.root/'proposals/a-1.json'
            path.parent.mkdir(exist_ok=True)
            path.write_text('{}')
            return dict(action='assess',message='Wait for the engineer.',steps=[]), {}
        with patch('aura.coaching_model.advise',side_effect=publish), self.assertRaises(ValueError):
            self.call()
        self.assertEqual(observed,['WORKER_RESERVED'])
        self.assertEqual(self.queue.snapshot()['coaching']['a']['assessment']['status'],'NOT_APPLIED')

    def test_expiry_keeps_the_question_for_review_but_refuses_late_answers(self):
        question = self.call('ask')
        item = self.queue.snapshot()['tasks']['a']
        expired = Queue(self.root/'run.db',clock=lambda:item['until']+1)
        after = expired.snapshot()
        self.assertEqual(after['tasks']['a']['state'],'BLOCKED')
        self.assertEqual(after['coaching']['a']['plan'],question)
        with self.assertRaises(ValueError):
            coaching.answer(self.root,'a',question['ref'],'No.','engineer-a')
        self.assertNotIn('a',progress(self.root).get('clarifications',[]))

    def test_failed_followup_still_forwards_only_the_answered_question(self):
        question = self.call('ask')
        coaching.answer(self.root,'a',question['ref'],'No.','engineer-a')
        with patch('aura.coaching_model.advise',side_effect=TimeoutError), self.assertRaises(TimeoutError):
            self.call()
        self.assertEqual(self.queue.snapshot()['coaching']['a']['followup']['status'],'NOT_APPLIED')
        with patch('aura.providers.propose',return_value=self.proposal('a')) as model:
            worker.generate(self.queue,self.queue.snapshot(),'a',PROFILE,self.root/'proposals/a-1.json')
        brief = model.call_args.args[0]['brief']
        self.assertIn(ASK['message'],brief)
        self.assertIn('No.',brief)
        self.assertNotIn(ASK['message'],(self.root/'outbox/b-1.json').read_text())
        self.assertEqual(progress(self.root)['tasks']['a']['stage'],'AWAITING_INSPECTION')
