"""Exercise the complete transfer offline, with two simulated local profiles."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import benchmark as b, transfer as flow, workforce
from aura.dialogue import read

ONE = dict(kind='ollama',model='coder:3b',timeout=300,max_tokens=256,num_thread=2,
           endpoint='http://127.0.0.1:11551/api/chat')
TWO = dict(ONE,model='coder:7b')
REFERENCE = ['{"answers":["LARK"]}', '{"add_to_left":13,"add_to_right":27}',
             '{"status":"MISSING"}','{"answers":["13","27"]}','{"left":18,"right":29}']


def metadata(profile):
    return dict(name=profile['model'],digest='1'*64 if profile==ONE else '2'*64,
                quantization='Q4',ollama='offline')


class Transfer(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        self.folder = base/'trial'
        self.out = list(REFERENCE)
        self.seen = []
        for stub in (patch.object(b,'_server',side_effect=metadata),
                     patch.object(b.providers,'_request',side_effect=self.respond),
                     patch.object(b.resource,'_directory',return_value=base)):
            stub.start()
            self.addCleanup(stub.stop)
        self.lock = b.lock(self.folder,flow.plan(ONE,TWO))

    def respond(self,endpoint,profile,key,contents):
        body = json.loads(contents)
        i = len(self.seen)
        self.assertIsNone(key)
        self.assertEqual(profile['model'],(ONE if i<2 else TWO)['model'])
        self.assertEqual(body['options']['num_predict'],256)
        self.seen.append(body['messages'][-1]['content'])
        content = self.out[i]
        return json.dumps(dict(message=dict(role='assistant',content=content),model=profile['model'],
                               done=True,done_reason='stop',eval_count=22)).encode()

    def trial(self):
        with redirect_stdout(io.StringIO()):
            result = flow.run(self.folder,self.lock)
        self.assertEqual(flow.verify(self.folder),result)
        return result

    def test_same_employee_public_brief_only_and_independent_abstention(self):
        self.assertEqual(self.trial()['status'],'PASS')
        self.assertEqual(len(self.seen),5)
        self.assertNotIn('13',self.seen[2])
        self.assertNotIn('27',self.seen[2])
        self.assertEqual(self.seen[2].split('\n\n')[-1],self.seen[4].split('\n\n')[-1])
        self.assertIn('13',self.seen[4])
        self.assertIn('27',self.seen[4])
        self.assertNotIn('18',self.seen[4])
        with workforce.connection(self.folder/'team.sqlite') as db:
            a,binding = workforce._history(db)
            self.assertEqual((a['epoch'],binding['epoch']),(1,2))
            self.assertEqual(a['id'],binding['transition']['source'])
            self.assertEqual(binding['transition']['reviewer'],'verifier')
        with self.assertRaises(FileExistsError):
            flow.run(self.folder,self.lock)
        self.assertEqual(len(self.seen),5)

    def test_wrong_first_model_admin_answer_prevents_assignment(self):
        self.out[0]='{"answers":["UNKNOWN"]}'
        self.assertEqual(self.trial()['requests'],1)

    def test_bad_handoff_never_published(self):
        self.out[1]='{"add_to_left":27,"add_to_right":13}'
        self.assertEqual(self.trial()['requests'],2)
        with workforce.connection(self.folder/'team.sqlite') as db:
            self.assertEqual(len(workforce._history(db)),1)

    def test_failed_recall_blocks_application(self):
        self.out[3]='{"answers":["13","26"]}'
        result = self.trial()
        self.assertEqual((result['requests'],result['application']),(4,'NOT_TESTED'))

    def test_correct_uninformed_answer_cannot_demonstrate_transfer(self):
        self.out[2]=REFERENCE[-1]
        self.assertEqual(self.trial()['status'],'INCONCLUSIVE')

    def test_wrong_application_distinct_from_recall(self):
        self.out[4]='{"left":13,"right":27}'
        result = self.trial()
        self.assertTrue(result['recall'])
        self.assertEqual((result['status'],result['applied_points']),('FAIL',0))

    def test_stale_before_handoff_prevents_publication(self):
        from aura import knowledge
        normal = flow._result
        def change(rows):
            if len(rows)==2:
                with workforce.connection(self.folder/'team.sqlite',write=True) as db:
                    note = knowledge.propose(db,flow.PROJECT,'drift','decision','Changed.',
                                             author='lead',source='review')
                    knowledge.review(db,note['id'],'verifier')
            return normal(rows)
        with patch.object(flow,'_result',side_effect=change),redirect_stdout(io.StringIO()):
            with self.assertRaisesRegex(ValueError,'source induction changed'):
                flow.run(self.folder,self.lock)
        self.assertEqual(len(self.seen),2)
        self.assertFalse((self.folder/'transition.json').exists())

    def test_refusal_is_not_a_handoff_even_with_correct_text(self):
        def refuse(url,cfg,key,raw):
            data=json.loads(self.respond(url,cfg,key,raw))
            if len(self.seen)==2:
                data['message']['refusal']='decline'
            return json.dumps(data).encode()
        with patch.object(b.providers,'_request',side_effect=refuse):
            trial=self.trial()
        self.assertEqual(trial['requests'],2)
        self.assertEqual(trial['handoff'],'UNVERIFIED')

    def test_modified_evidence_refused(self):
        self.trial()
        path = self.folder/'control.json'
        row = read(path)
        row['request']['messages'][-1]['content']+='new fact'
        path.write_text(json.dumps(row))
        with self.assertRaises(ValueError):
            flow.verify(self.folder)

    def test_misdirected_transition_or_public_revision_rejected(self):
        self.trial()
        path = self.folder/'transition.json'
        original = read(path)
        for name,value in [('role','specialist'),('employee','other'),('model','other'),
                           ('epoch',4),('onboarding','PASS')]:
            path.write_text(json.dumps(dict(original,**{name:value})))
            with self.assertRaises(ValueError):
                flow.verify(self.folder)
        path.write_text(json.dumps(original))
        from aura import knowledge
        with workforce.connection(self.folder/'team.sqlite',write=True) as db:
            note = knowledge.propose(db,flow.PROJECT,'new','decision','New calibration.',
                                     author='lead',source='review')
            knowledge.review(db,note['id'],'verifier')
            knowledge.retire(db,note['id'],'verifier',reason='No longer current.')
        with self.assertRaises(ValueError):
            flow.verify(self.folder)

    def test_wrong_approval_and_same_local_model(self):
        with self.assertRaises(ValueError):
            flow.plan(ONE,ONE)
        with self.assertRaises(ValueError):
            flow.run(self.folder,'b'*64)
        self.assertFalse(self.seen)
