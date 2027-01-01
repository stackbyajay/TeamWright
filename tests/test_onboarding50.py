"""Reviewed offline adapters exercise comprehension gates. No provider network."""
from argparse import ArgumentParser
from contextlib import redirect_stderr
from io import StringIO
import json
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import knowledge, onboarding, providers, resource, routing, workforce


QUESTIONS = [
    dict(question='How many bits are in the frame?', answer='24'),
    dict(question='Which byte order applies?', answer='Little Endian'),
]
CORRECT = {'answers':['24','  Little   Endian  ']}
PRACTICAL = QUESTIONS + [dict(kind='application', question='How many bytes per frame?',
                              input='One frame of 24 contiguous bits', answer='3')]
PRACTICAL_CORRECT = {'answers':CORRECT['answers']+['3']}


def examine(packet, profile):
    """The provider-facing input is intentionally restricted."""
    assert packet['ticket']=='planning-only' and packet['public_tests']=={}
    request=json.loads(packet['brief'])
    practical = len(request['questions']) == 3
    questions = [row['question'] for row in QUESTIONS]
    if practical:
        questions.append('How many bytes per frame? Input: One frame of 24 contiguous bits')
    assert request==dict(knowledge=['Use little endian.','Use 24 bits.'],
                         questions=questions)
    assert profile['timeout']==120 and profile['max_tokens']==256
    return dict(ticket=packet['ticket'],files={'plan.json':json.dumps(PRACTICAL_CORRECT if practical else CORRECT)})


class Onboarding(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'workforce.sqlite'
        self.project = 'capture_'+token_hex(5)
        self.config = dict(kind='custom',model='fixture-model',
                           adapter='tests.test_onboarding50:examine',timeout=300,max_tokens=256)
        self.author = 'trainer'
        self.employee = 'eva'
        workforce.create(self.path)
        with workforce.connection(self.path,write=True) as db:
            self.binding = workforce.enrol(db,self.project,self.employee,routing.describe(self.config,['adc']))
            self.publish(db,'*','order','Use little endian.')
            self.bits = self.publish(db,self.project,'width','Use 24 bits.')
            self.publish(db,self.project,'postmortem','Private manager note.',visibility='private')
            self.publish(db,'different','other','Other project note.')
            knowledge.propose(db,self.project,'draft','decision','Unreviewed note.',
                              author='architect',source='unreviewed')
        self.exam = self.install()
        self.addCleanup(self.cleanup_lock)

    def cleanup_lock(self):
        key = resource.digest([self.project, self.employee])
        (resource._directory()/('member.'+key)).unlink(missing_ok=True)

    def publish(self, db, scope, key, value, **kw):
        note = knowledge.propose(db,scope,key,'decision',value,author='architect',
                                 source='private-source',**kw)
        return knowledge.review(db,note['id'],'maintainer')['id']

    def install(self, questions=QUESTIONS, author='trainer', reviewer='verifier'):
        with workforce.connection(self.path,write=True) as db:
            return onboarding.exam(db,self.project,questions,author=author,reviewer=reviewer)

    def check(self, **changes):
        return onboarding.check(self.path,self.project,self.employee,
                                 **dict(dict(config=self.config,approved=True),**changes))

    def ready(self):
        with workforce.connection(self.path) as db:
            return onboarding.ready(db,self.project,self.employee)

    def test_only_current_public_notes_reach_selected_provider(self):
        self.assertIsNone(self.ready())
        result = self.check()
        self.assertEqual(result['status'],'PASS')
        self.assertEqual(result['identity']['mode'],'FIXTURE')
        self.assertEqual(self.ready(),result['id'])
        printed = json.dumps([self.exam,result])
        for secret in ['Little Endian','answers','question','private-source','Private manager note.']:
            self.assertNotIn(secret,printed)

    def test_no_call_without_explicit_consent_and_binding(self):
        with patch.object(providers,'lead') as call:
            for mutation in [dict(approved=False),dict(approved=1),
                             dict(config=dict(self.config,model='another')),
                             dict(config=dict(self.config,max_tokens=128))]:
                with self.subTest(change=mutation), self.assertRaises(ValueError):
                    self.check(**mutation)
            call.assert_not_called()
        self.assertIsNone(self.ready())

    def test_independence_and_minimum_content(self):
        for questions in ([],[QUESTIONS[0]]*2,[{'question':'What size?','answer':''}],
                          [{'question':'What size?','answer':'tbd'}],
                          [{'question':'abc','answer':'abc'}],
                          [dict(QUESTIONS[0],hint='do not send')],QUESTIONS*7):
            with self.subTest(questions=questions),self.assertRaises(ValueError):
                self.install(questions)
        with self.assertRaises(ValueError):
            self.install(author='trainer',reviewer='Trainer')
        for changes in (dict(author=self.employee),dict(reviewer=self.employee.upper())):
            self.install(**changes)
            with patch.object(providers,'lead') as call, self.assertRaises(ValueError):
                self.check()
            call.assert_not_called()
        with workforce.connection(self.path,write=True) as db:
            with self.assertRaises(ValueError):
                onboarding.exam(db,'*',QUESTIONS,author='trainer',reviewer='qa')

    def test_later_failure_revokes_even_a_previous_pass(self):
        self.check()
        for response in [dict(answers=['Little Endian','24']), dict(answers=[24,'little endian']),
                         dict(answers=['24']),dict(answers=[]),dict(answers=['24','wrong']),
                         dict(answers=['24','little endian'],comment='Private reply')]:
            with self.subTest(reply=response), patch.object(providers,'lead',return_value=(response,None)) as call:
                result = self.check()
                self.assertEqual(call.call_count,1)
                self.assertEqual(result['status'],'FAIL')
                self.assertIsNone(self.ready())
                self.assertNotIn('Private reply',json.dumps(result))

    def test_device_hold_preserves_existing_proof(self):
        first=self.check()['id']
        device={'name':self.project,'slots':1}
        try:
            with resource.guard(device),patch.object(providers,'lead') as call:
                with self.assertRaises(resource.ResourceBusy):
                    self.check(resource=device)
                call.assert_not_called()
            self.assertEqual(self.ready(),first)
        finally:
            for p in resource._directory().glob(self.project+'.*'):
                p.unlink(missing_ok=True)

    def test_malformed_answer_and_untrusted_extra_material_stay_private(self):
        with patch.object(providers,'_custom',return_value={
                'ticket':'planning-only','files':{'plan.json':'{"answers":[],"answers":["unexpected"]}'}}):
            result=self.check()
        self.assertEqual(result['reason'],'INVALID_RESPONSE')
        self.assertNotIn('unexpected',json.dumps(result))
        self.assertIsNone(self.ready())

    def test_handoff_and_departure_remove_access_but_keep_project_facts(self):
        self.check()
        with workforce.connection(self.path,write=True) as db:
            handoff=knowledge.propose(db,self.project,'handoff','handoff','Keep the original format.',
                                      author=self.employee,employee_id=self.employee,
                                      epoch=self.binding['epoch'],source='original decision')
            knowledge.review(db,handoff['id'],'colleague')
            workforce.leave(db,self.project,self.employee,previous=self.binding['id'])
        self.assertIsNone(self.ready())
        with patch.object(providers,'lead') as call,self.assertRaises(ValueError):
            self.check()
        call.assert_not_called()
        with workforce.connection(self.path) as db:
            papers=knowledge.snapshot(db,self.project)['public']
            self.assertIn(handoff['id'],[item['id'] for item in papers])

    def test_timeout_crash_and_restart_require_fresh_check(self):
        self.check()
        with patch.object(providers,'lead',side_effect=TimeoutError('do not disclose')):
            result = self.check()
            self.assertEqual(result['reason'],'TIMEOUT')
            self.assertNotIn('disclose',json.dumps(result))
        self.assertIsNone(self.ready())
        self.check()
        with patch.object(providers,'lead',side_effect=KeyboardInterrupt()),self.assertRaises(KeyboardInterrupt):
            self.check()
        self.assertIsNone(self.ready())
        self.assertEqual(self.check()['status'],'PASS')

    def test_completed_after_deadline_is_not_accepted(self):
        with patch.object(onboarding.time,'monotonic',side_effect=[1,121]):
            self.assertEqual(self.check()['reason'],'TIMEOUT')
        self.assertIsNone(self.ready())

    def test_member_epoch_and_model_change_require_recheck(self):
        self.install(PRACTICAL)
        self.check()
        first = self.ready()
        prior = self.binding
        for model in ('new-fixture','fixture-model'):
            self.config['model']=model
            with workforce.connection(self.path,write=True) as db:
                prior = workforce.enrol(db,self.project,self.employee,routing.describe(self.config,['adc']),
                                        previous=prior['id'])
            self.assertIsNone(self.ready())
            result = self.check()
            self.assertEqual(result['status'],'PASS')
            self.assertEqual(result['id'], self.ready())
            self.assertNotEqual(first,self.ready())

    def test_wrong_reported_provider_identity(self):
        model = dict(kind='ollama',model='v1')
        with workforce.connection(self.path,write=True) as db:
            workforce.enrol(db,self.project,self.employee,routing.describe(model,[]),previous=self.binding['id'])
        self.install(PRACTICAL)
        with patch.object(providers,'lead',return_value=(PRACTICAL_CORRECT,'v2')):
            self.assertEqual(self.check(config=model)['status'],'FAIL')
        self.assertIsNone(self.ready())

    def test_modified_knowledge_revokes_only_affected_proofs(self):
        proof = self.check()['id']
        with workforce.connection(self.path,write=True) as db:
            self.publish(db,'other','width','Use 16 bits.')
            self.publish(db,self.project,'manager','Leave unchanged.',visibility='private')
        self.assertEqual(proof,self.ready())
        with workforce.connection(self.path,write=True) as db:
            self.publish(db,self.project,'width','Use 20 bits.',prior=self.bits)
        self.assertIsNone(self.ready())
        with self.assertRaises(ValueError):
            self.check()

    def test_exam_replaced_during_provider_call_cannot_grant_proof(self):
        def replace(*unused):
            self.assertIsNone(self.ready())
            self.install()
            return CORRECT,None
        self.check()
        with patch.object(providers,'lead',side_effect=replace):
            self.assertEqual(self.check()['reason'],'STALE')
        self.assertIsNone(self.ready())

    def test_shared_member_cannot_make_a_second_call(self):
        proof=self.check()['id']
        with resource.admission(dict(project_id=self.project,roster={self.employee:'core'}),self.employee):
            with patch.object(providers,'lead') as call,self.assertRaises(resource.ResourceBusy):
                self.check()
            call.assert_not_called()
        self.assertEqual(proof,self.ready())

    def test_ledger_tail_loss_cannot_restore_a_pass(self):
        self.check()
        with patch.object(providers,'lead',return_value=({'answers':['no','no']},None)):
            self.check()
        with workforce.connection(self.path,write=True) as db:
            db.execute('DELETE FROM onboarding_events WHERE seq>3')
        with self.assertRaises(ValueError):
            self.ready()

    def test_cli_requires_reviewed_question_file_and_explicit_call(self):
        parser=ArgumentParser()
        onboarding.add_cli(parser.add_subparsers(required=True))
        def cli(op,*args):
            cmd=parser.parse_args(['onboard',op,str(self.path),self.project,*args])
            return cmd.handler(cmd)
        key=self.root/'questions.json'
        key.write_text(json.dumps(QUESTIONS))
        cfg=self.root/'profiles.toml'
        cfg.write_text('[profiles.eva]\n'+''.join(f'{k}={json.dumps(v)}\n' for k,v in self.config.items()))
        receipt=cli('exam',str(key),'--author','trainer','--reviewer','qa')
        self.assertEqual(receipt['count'],2)
        self.assertEqual(cli('status',self.employee)['status'],'REQUIRED')
        with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
            cli('check',self.employee,'--config',str(cfg))
        result=cli('check',self.employee,'--config',str(cfg),'--approve-call')
        self.assertEqual(cli('status',self.employee)['proof'],result['id'])
