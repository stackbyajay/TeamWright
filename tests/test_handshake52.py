from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.handshake import exchange, main, probe
from aura.engineering import digest


class Handshake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.r, self.m = (self.root / f'{label}.sqlite' for label in ('review', 'muse'))
        self.args = ('example/ops#7', 'tw-dry-1')
        self.request = self.ask('open')

    def ask(self, action, *items):
        return exchange(self.r, action, *self.args, *items)

    def reply(self, action='answer', *items):
        return exchange(self.m, action, *self.args, *(items or (self.request,)))

    def pair(self):
        return self.reply(), self.reply()

    def test_offline_only(self):
        with patch('socket.socket', side_effect=AssertionError('network')):
            record = probe()
        self.assertEqual(record['status'], 'TRANSCRIPT_MATCH')
        self.assertFalse(record['transport_verified'] or record['authority_granted'])
        self.assertEqual((record['provider_calls'],record['spend']), (0,0))

    def test_duplicate_concurrent_requests_one_receipt(self):
        with ThreadPoolExecutor(6) as pool:
            answers = list(pool.map(lambda _: self.reply(), range(12)))
        self.assertEqual(sum(a['event']=='ECHO' for a in answers), 1)
        self.assertEqual(sum(a['event']=='DUPLICATE' for a in answers), 11)
        self.assertEqual(len({a['receipt'] for a in answers}), 1)

    def test_restart_and_lost_response_recovery(self):
        with self.assertRaises(ValueError):
            self.reply('recover')
        first = self.reply()
        self.assertEqual(first, self.reply('recover'))
        second = self.reply()
        reviewed = self.ask('review', first, second)
        self.assertEqual(self.ask('open'), self.request)
        ack = self.reply('confirm', reviewed)
        complete = self.ask('finish', ack)
        self.assertEqual(complete['recorded_executions'], 1)
        self.assertEqual(complete['value'], 41)
        self.assertEqual(self.reply('recover'), first)
        self.assertEqual(self.reply(), second)
        self.assertEqual(self.ask('review',first,second), reviewed)
        self.assertEqual(self.reply('confirm',reviewed), ack)
        self.assertEqual(self.ask('finish',ack), complete)

    def test_work_order_cannot_grant_other_actions(self):
        for field, value in {'spend':1,'value':True,'provider_calls':False,'action':'infer',
                             'publish':True,'deploy':True,'revision':2,'job':'tw-dry-other',
                             'external':True,'channel':'example/ops#8'}.items():
            changed = dict(self.request, **{field:value})
            del changed['scope_id']
            changed['scope_id'] = digest(changed)
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.reply('answer',changed)
        self.assertEqual(self.reply()['event'],'ECHO')

    def test_no_role_mixing_wrong_channels_or_public_project(self):
        with self.assertRaises(ValueError):
            self.ask('answer',self.request)
        for name in ('stackbyajay/TEAMWRIGHT#1','StackByAjay/TeamWright#12','org/repo#0',
                     'org/repo#1\n','org/repo','https://example.com','public'):
            with self.subTest(channel=name), self.assertRaises(ValueError):
                exchange(self.m,'open',name,'tw-dry-job')
        with self.assertRaises(ValueError):
            exchange(self.r,'open','example/ops#8',self.args[1])

    def test_each_ledger_is_dedicated_to_one_role(self):
        from contextlib import closing
        import sqlite3
        path = self.root / 'other.sqlite'
        with closing(sqlite3.connect(path)) as db:
            db.execute('CREATE TABLE user_data (name TEXT)')
            with self.assertRaisesRegex(ValueError, 'dedicated'):
                exchange(path, 'open', *self.args)
            self.assertEqual(db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall(),
                             [('user_data',)])
        other = (self.args[0], 'tw-dry-next')
        request = exchange(self.r, 'open', *other)
        self.reply()
        with self.assertRaisesRegex(ValueError,'role'):
            exchange(self.m,'open',*other)
        with self.assertRaisesRegex(ValueError,'role'):
            exchange(self.r,'answer',*other,request)
        self.assertEqual(exchange(self.m,'answer',*other,request)['event'], 'ECHO')

    def test_must_match_original_challenge_after_restart(self):
        other = exchange(self.root/'other','open',*self.args)
        self.assertNotEqual(self.request['scope_id'], other['scope_id'])
        first, second = self.pair()
        with self.assertRaises(ValueError):
            self.reply('answer',other)
        with self.assertRaises(ValueError):
            exchange(self.root/'other','review',*self.args,first,second)

    def test_receiver_requires_duplicate_and_independent_review(self):
        first = self.reply()
        with self.assertRaises(ValueError):
            self.ask('review',first,first)
        with self.assertRaises(ValueError):
            self.reply('confirm',first)
        with self.assertRaises(ValueError):
            self.ask('finish',first)
        second = self.reply()
        for field,value in dict(receipt='0'*32, value=42, executions=2, event='echo').items():
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.ask('review',first,dict(second,**{field:value}))
        checked = self.ask('review',first,second)
        with self.assertRaises(ValueError):
            self.reply('confirm',dict(checked,evidence='bad'))
        ack = self.reply('confirm',checked)
        with self.assertRaises(ValueError):
            self.ask('finish',dict(ack,acknowledgement='other'))
        self.assertTrue(self.ask('finish',ack)['duplicate'])

    def test_cli_rejects_malformed_inputs_before_receipt(self):
        file = self.root/'input.json'
        args = ['answer',str(self.m),*self.args,str(file)]
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            for bad in ('{"a":1,"a":2}', 'false', ' '*4097, '[', '{'+('"x":['*1200)):
                file.write_text(bad)
                self.assertEqual(main(args),2)
            file.write_text(json.dumps(self.request))
            self.assertEqual(main(args),0)
        self.assertEqual(json.loads(out.getvalue())['event'],'ECHO')
