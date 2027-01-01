import json
from unittest import TestCase
from unittest.mock import patch

from aura import providers


class WorkerResponses(TestCase):
    cfg = dict(kind='ollama',model='trial:3b',max_tokens=256)
    packet = dict(ticket='unit',brief='Fix counter',instructions='JSON',
                  files={'fix.py':'pass'},public_tests={})
    fence = chr(96)*3

    def response(self,content,count=30):
        return json.dumps(dict(message=dict(role='assistant',content=content),model='trial:3b',
                               done=True,done_reason='stop',eval_count=count)).encode()

    @patch.object(providers,'_request')
    def test_single_json_wrapper_keeps_contract(self,send):
        files = {'fix.py':'def x():\n    return 42\n'}
        send.return_value = self.response(self.fence+'json\n'+json.dumps(files)+'\n'+self.fence)
        self.assertEqual(providers.propose(self.packet,self.cfg)['files'],files)
        send.assert_called_once()
        for obj in ('{"extra.py":"pass"}','{"fix.py":"pass"}','{"fix.py":"x","fix.py":"y"}'):
            send.return_value = self.response(self.fence+'\n'+obj+'\n'+self.fence)
            with self.assertRaises(ValueError):
                providers.propose(self.packet,self.cfg)

    @patch.object(providers,'_request')
    def test_induction_rejects_impossible_counts(self,send):
        for number in [333,0,-1,True,'1']:
            send.return_value = self.response('{"answers":["ok"]}',number)
            with self.assertRaises(ValueError):
                providers.lead('task','return JSON',self.cfg)
