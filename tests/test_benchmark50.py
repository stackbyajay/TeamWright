"""Mock transport, real registry, induction, records, admission and offline grading."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import benchmark as b, benchmark_report as report

DATASET = Path(__file__).resolve().parents[1]/'vendor/human-eval/HumanEval.jsonl.gz'
PROFILE = dict(kind='ollama',model='local:3b',num_thread=2,timeout=300,max_tokens=256,
               endpoint='http://127.0.0.1:11434/api/chat')
MODEL = dict(name=PROFILE['model'],digest='a'*64,quantization='Q4_K_M',ollama='test')


def reply(content,role='assistant'):
    return json.dumps(dict(message=dict(role=role,content=content),model=PROFILE['model'],done=True,
                           done_reason='stop',eval_count=23,eval_duration=9000000000)).encode()


class EndToEnd(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.home = root/'home'
        self.audio,self.human = root/'audio', root/'human'
        self.responses = [reply('{"answers":["0"]}')]+[reply('{}') for _ in range(5)]
        for stub in [patch.object(b.resource,'_directory',return_value=root),
                     patch.object(b,'_server',return_value=MODEL)]:
            stub.start()
            self.addCleanup(stub.stop)
        fake = patch.object(b.providers,'_request',side_effect=self.responses)
        self.send = fake.start()
        self.addCleanup(fake.stop)
        self.plan = b.plan(PROFILE,b.AUDIO)
        self.key = b.lock(self.audio,self.plan)
        self.hkey = b.lock(self.human,b.plan(PROFILE,b.HUMAN,DATASET))

    def test_single_induction_two_distinct_locks_no_replay(self):
        with self.assertRaises(ValueError):
            b.run(self.human,self.home,self.hkey,DATASET)
        with self.assertRaises(ValueError):
            b.run(self.audio,self.audio,self.key)
        with self.assertRaises(ValueError):
            b.run(self.audio,self.home,'a'*64)
        self.send.assert_not_called()
        b.run(self.audio,self.home,self.key)
        self.assertEqual(self.send.call_count,6)
        with self.assertRaises(ValueError):
            b.run(self.audio,self.home,self.key)
        duplicate = self.home/'again'
        b.lock(duplicate,self.plan)
        with self.assertRaises(FileExistsError):
            b.run(duplicate,self.home,self.key)
        self.assertEqual(self.send.call_count,6)
        self.send.side_effect = [reply('    return False') for _ in range(10)]
        b.run(self.human,self.home,self.hkey,DATASET)
        self.assertEqual(self.send.call_count,16)
        self.assertEqual(b.read(self.human/'induction.json'),b.read(self.audio/'induction.json'))
        prompts = report.human_eval.tasks(DATASET)
        for item, observed in zip(prompts.values(),self.send.call_args_list[6:]):
            body = json.loads(observed.args[3])
            self.assertEqual(body['messages'][1]['content'],item)
            self.assertNotIn('format',body)
            self.assertEqual(body['options']['num_predict'],256)

    def test_induction_failure_withholds_all_five(self):
        self.send.side_effect = [reply('{"answers":["8"]}')]
        b.run(self.audio,self.home,self.key)
        self.assertEqual(self.send.call_count,1)
        checked = report.verify(self.audio)
        self.assertEqual(checked['counts']['blocked'],5)
        self.assertIsNone(checked['points'])

    def test_history_changes_or_wrong_reviewer_rejected(self):
        b.run(self.audio,self.home,self.key)
        with self.assertRaises(ValueError):
            report.review(self.audio,'11111','  Lead  ','other')
        report.review(self.audio,'00000','reviewer','Empty object.')
        row = report.verify(self.audio)
        with self.assertRaises(ValueError):
            report.compare(row,row)
        other = dict(row,record='b'*64)
        self.assertEqual(report.compare(row,other)['change']['points'],0)
        with self.assertRaises(ValueError):
            report.compare(row,dict(other,lock='wrong'))
        (self.audio/'01.json').write_text('{}')
        with self.assertRaises(ValueError):
            report.verify(self.audio)

    def test_model_drift_prevents_dispatch(self):
        with patch.object(b,'_server',return_value=dict(MODEL,digest='b'*64)):
            with self.assertRaises(ValueError):
                b.run(self.audio,self.home,self.key)
        self.send.assert_not_called()

    def test_call_failures_do_not_repeat(self):
        self.send.side_effect = [self.responses[0],reply('hi',role='user'),TimeoutError(),
                                 reply('hi'),reply('plain text'),reply('hi')]
        b.run(self.audio,self.home,self.key)
        self.assertEqual(self.send.call_count,6)
        self.assertEqual([row['status'] for row in b.read(self.audio/'calls.json')['rows']],
                         ['ERROR','TIMEOUT','RETURNED','RETURNED','RETURNED'])
        report.review(self.audio,'00000','reviewer','No answer.')
        checked = report.verify(self.audio)
        self.assertEqual(checked['counts']['graded'],3)
        self.assertIsNone(checked['tokens_per_second'])
