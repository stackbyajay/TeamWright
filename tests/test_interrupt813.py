"""Process-level checks of the packaged dispatcher using synthetic I/O only."""
import fcntl
import os
from pathlib import Path
import signal
from unittest import TestCase
from unittest.mock import patch
from tests import test_dispatch813 as base
from tools import dispatch813 as d


class Interruption(TestCase):
    @classmethod
    def setUpClass(cls):
        base.Run.setUpClass()

    def setUp(self):
        self.fixture=base.Run()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.options=self.fixture.args_for()
        self.events=self.fixture.home/'synthetic-requests'

    def sent(self,body):
        key=self.fixture.tags[d.digest(body)]
        with self.events.open('ab') as f:
            f.write(('.'.join(key)+'\n').encode())
            f.flush()
            os.fsync(f.fileno())
        return self.fixture.transport(body)

    def crash(self,where):
        original=d.record
        def hook(home,label,entry):
            if where=='before_reserve' and label=='bitmasks-01.diagnose.reserved':
                os.kill(os.getpid(),signal.SIGKILL)
            if where == 'before_receipt' and label == 'state-01.diagnose.receipt':
                # Kill only when the synthetic response has already been parsed and metered.
                if entry['status'] == 'EXACT' and entry['list_price_microusd'] > 0:
                    os.kill(os.getpid(), signal.SIGKILL)
            original(home,label,entry)
            if where=='after_receipt' and label=='state-01.diagnose.receipt':
                os.kill(os.getpid(),signal.SIGKILL)
        def send(body):
            answer=self.sent(body)
            if where=='unknown' and len(self.fixture.calls)==2:
                os.kill(os.getpid(),signal.SIGKILL)
            return answer
        pid=os.fork()
        if not pid:
            try:
                with patch.object(d,'record',hook):
                    d._run(**dict(self.options,transport=send))
            finally:
                os._exit(90)
        _,status=os.waitpid(pid,0)
        self.assertEqual(os.waitstatus_to_exitcode(status),-signal.SIGKILL)
        self.assertEqual(len(self.events.read_text().splitlines()),2)

    def restart(self):
        output=d._run(**dict(self.options,transport=self.sent))
        self.assertEqual(output['attempts'],10)
        self.assertEqual(self.events.read_text().splitlines(),[t+'.diagnose' for t in d.ids(1)])

    def test_before_reservation(self):
        self.crash('before_reserve')
        self.restart()

    def test_after_receipt(self):
        self.crash('after_receipt')
        self.restart()

    def test_unknown_payment(self):
        self.check_uncertain('unknown')

    def test_processed_response_before_durable_receipt(self):
        self.check_uncertain('before_receipt')

    def check_uncertain(self, where):
        self.crash(where)
        self.assertFalse((self.fixture.home / 'state-01.diagnose.receipt').exists())
        with self.assertRaises(ValueError):
            self.restart()
        out=d._run(self.fixture.home,1,'diagnose',self.fixture.m,'FIXTURE')
        self.assertEqual(out['uncertain'],['state-01.diagnose'])
        self.assertEqual(len(self.events.read_text().splitlines()),2)
        self.assertIsNone(out['cumulative_microusd'])

    def test_competing_operator(self):
        with (self.fixture.home/'lock').open('ab') as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                self.restart()
        self.assertFalse(self.events.exists())
