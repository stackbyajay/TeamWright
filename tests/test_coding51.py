from contextlib import redirect_stdout
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from aura import benchmark as b, coding
from tests.test_benchmark50 import PROFILE,MODEL,reply

DATA = Path(__file__).resolve().parents[1]/'vendor'


class Coding(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder,self.home = self.root/'run',self.root/'staff'
        for stub in (patch.object(b,'_server',return_value=MODEL),
                     patch.object(b.resource,'_directory',return_value=self.root),
                     patch.object(b.providers,'_request',side_effect=self.respond)):
            self.send=stub.start()
            self.addCleanup(stub.stop)
        self.plan=b.plan(PROFILE,b.CODING,DATA)
        self.key=b.lock(self.folder,self.plan)

    def respond(self,url,profile,key,data):
        i=self.send.call_count
        if i==1:
            return reply('{"answers":["0"]}')
        self.assertEqual(json.loads(data),self.plan['tasks'][i-2]['body'])
        fence=chr(96)*3
        msg = '    return False\n'
        row=json.loads(reply(fence+'python\n'+msg+fence if i<12 else msg))
        if i==12:
            row['message']['refusal']='decline'
        if i==13:
            row['message']['function_call']={'name':'other'}
        if i==14:
            row['done_reason']='length'
        return json.dumps(row).encode()

    def test_validate_all_markers_before_scoring_and_separate_format(self):
        with redirect_stdout(io.StringIO()):
            b.run(self.folder,self.home,self.key,DATA)
        self.assertEqual(self.send.call_count,26)
        with patch.object(coding.exercises51,'grade',return_value=dict(status='PASS',reason='fixture')) as grade:
            total = coding.verify(self.folder,DATA)
            self.assertEqual(grade.call_count,22)
            self.assertEqual(total['overall']['fenced_passes'],10)
            self.assertEqual(total['overall']['raw_passes'],12)
            self.assertEqual(total['overall']['ungraded'],2)
            self.assertEqual(total['overall']['possible'],250)
            self.assertIsNone(total['overall']['tokens_per_second'])
            self.assertEqual(total['rows'][12]['reason'],'OUTPUT_LIMIT')
            with self.assertRaises(ValueError):
                coding.compare(total,total)
            with self.assertRaises(ValueError):
                b.run(self.folder,self.home,self.key,DATA)
            for f in ['00.start','03.json','approved.json','receipt.json','calls.json']:
                path=self.folder/f
                original=path.read_bytes()
                path.write_text('{}')
                with self.assertRaises((ValueError,KeyError)):
                    coding.verify(self.folder,DATA)
                path.write_bytes(original)
            self.assertEqual(grade.call_count,22)

    def test_stale_inputs_rejected_before_any_call(self):
        self.home.mkdir()
        for path in (self.folder/'00.json',self.folder/'calls.json',self.home/'induction.json'):
            path.write_text('{}')
            with self.assertRaises(ValueError):
                b.run(self.folder,self.home,self.key,DATA)
            path.unlink()
        self.send.assert_not_called()

    def test_failed_induction_never_scores_the_suite(self):
        self.send.side_effect=[reply('{"answers":["1"]}')]
        with redirect_stdout(io.StringIO()):
            b.run(self.folder,self.home,self.key,DATA)
        self.assertEqual(self.send.call_count,1)
        result = coding.verify(self.folder,DATA)
        self.assertIsNone(result['overall']['points'])
        self.assertEqual(result['overall']['ungraded'],25)
        self.assertEqual(result['attempts'],0)
