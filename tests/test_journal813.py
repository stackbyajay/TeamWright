"""Offline-only journal, status, and provisional accounting controls."""
from contextlib import redirect_stderr
from io import StringIO
from unittest import TestCase
from unittest.mock import patch

from tests import test_dispatch813 as fixture
from tools import dispatch813 as d


class Journal(TestCase):
    @classmethod
    def setUpClass(cls):
        fixture.Run.setUpClass()

    def setUp(self):
        self.case=fixture.Run()
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.options=self.case.args_for()
        self.home=self.case.home

    def status(self,home=None):
        return d._run(home or self.home,1,'diagnose',self.case.m,'FIXTURE')

    def test_unknown_response_status_freezes_stage_and_keeps_valid_counts(self):
        for status in ('in_progress','pending','failed','incomplete','unexpected',None):
            with self.subTest(status=status):
                folder=self.home/str(status)
                self.case.calls.clear()
                def pending(body):
                    r=self.case.transport(body)
                    r['steps']=[]
                    r['usage'].update(total_output_tokens=0,total_thought_tokens=0,total_tokens=1090)
                    if status is None:
                        del r['status']
                    else:
                        r['status']=status
                    return r
                args=dict(self.options,home=folder,transport=pending)
                result=d._run(**args)
                self.assertEqual(self.status(folder),result)
                self.assertEqual(result['attempts'],1)
                self.assertIsNone(result['cumulative_microusd'])
                self.assertEqual(result['uncertain'],['audio-01.diagnose'])
                self.assertEqual(result['reserved_unknown_microusd'],d.MAX_STAGE)
                row=result['rows']['audio-01.diagnose']
                self.assertEqual(row['status'],'HOLD')
                self.assertEqual(row['provisional_usage']['input'],1090)
                self.assertNotIn('list_price_microusd',row)
                with self.assertRaisesRegex(ValueError,'unresolved charge'):
                    d._run(**args)
                self.assertEqual(len(self.case.calls),1)

    def test_nonfinal_usage_does_not_replace_known_subtotal(self):
        def partial(body):
            response=self.case.transport(body)
            if len(self.case.calls)==2:
                response['status']='in_progress'
            return response
        result=d._run(**dict(self.options,transport=partial))
        self.assertEqual(result['known_microusd'],37560)
        self.assertIsNone(result['cumulative_microusd'])
        self.assertEqual(result['attempts'],2)

    def test_missing_state_status_does_not_create_anything(self):
        for folder in (self.home/'missing', self.home):
            with self.assertRaisesRegex(ValueError,'missing journal'):
                self.status(folder)
        self.assertEqual(list(self.home.iterdir()),[])
        (self.home/'lock').touch()
        with self.assertRaisesRegex(ValueError,'missing journal'):
            self.status()
        self.assertEqual(list(self.home.iterdir()),[self.home/'lock'])

    def test_disappearing_receipt_stops_before_next_reservation(self):
        def lose(body):
            r=self.case.transport(body)
            if len(self.case.calls)==2:
                (self.home/'audio-01.diagnose.receipt').unlink()
            return r
        with self.assertRaisesRegex(ValueError,'journal loss'):
            d._run(**dict(self.options,transport=lose))
        self.assertEqual(len(self.case.calls),2)
        self.assertFalse((self.home/'bitmasks-01.diagnose.reserved').exists())

    def test_missing_final_receipt_cannot_return_success(self):
        real=d.record
        def lose(home,label,entry):
            real(home,label,entry)
            if label=='boundaries-02.diagnose.receipt':
                (home/label).unlink()
        with patch.object(d,'record',lose),self.assertRaisesRegex(ValueError,'journal loss'):
            d._run(**self.options)
        self.assertEqual(len(self.case.calls),10)

    def test_unlogged_reservation_stops_before_transport(self):
        real=d.record
        def skip_log(home,label,entry):
            if label.endswith('.reserved'):
                d.save(home/label,dict(entry=entry,sha256=d.digest(entry)))
            else:
                real(home,label,entry)
        with patch.object(d,'record',skip_log),self.assertRaisesRegex(ValueError,'journal loss'):
            d._run(**self.options)
        self.assertEqual(self.case.calls,[])

    def test_consistent_disk_rollback_still_fails_memory_comparison(self):
        real=d.record
        def rollback(home,label,entry):
            real(home,label,entry)
            if label=='state-01.diagnose.receipt':
                for suffix in ('.reserved','.receipt'):
                    (home/('state-01.diagnose'+suffix)).unlink()
                log=home/'history'
                log.write_bytes(b''.join(log.read_bytes().splitlines(keepends=True)[:-2]))
        with patch.object(d,'record',rollback),self.assertRaisesRegex(ValueError,'journal changed'):
            d._run(**self.options)
        self.assertEqual(len(self.case.calls),2)

    def test_live_issue_denied_before_state_or_transport(self):
        folder=self.home/'unused'
        with patch.object(d.carbon,'post') as guard,patch.object(d,'live_home',return_value=folder):
            with self.assertRaisesRegex(ValueError,'live issue disabled'):
                d._run(**dict(self.options,mode='LIVE',home=folder,transport=guard))
            with self.assertRaisesRegex(ValueError,'fixture transport only'):
                d._run(**dict(self.options,home=folder,transport=guard))
            guard.assert_not_called()
        self.assertFalse(folder.exists())

    def test_cli_issue_denied_before_opening_inputs(self):
        args=['dispatch813','issue','1','diagnose','--release','unused','--preflight','unused']
        errors=StringIO()
        with patch.object(d.sys,'argv',args),patch.object(d,'read') as read, \
                patch.object(d,'_run') as run,redirect_stderr(errors),self.assertRaises(SystemExit):
            d.main()
        self.assertIn('live issue disabled',errors.getvalue())
        run.assert_not_called()
        read.assert_not_called()
