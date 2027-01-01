"""A scoped lead can release its own branch while another lead is blocked."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from contextlib import redirect_stdout
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest

from aura import dialogue
from aura.__main__ import main
from aura.manager import dispatch
from aura.pool import run_wave
from aura.queue import Queue
from aura.audit import _schedule

PROJECT = Path(__file__).parent/'fixtures/delegation'


def local(packet, profile):
    module, = packet['files']
    return dict(ticket=packet['ticket'], files={module: (PROJECT/'reference'/module).read_text()})


class ScopedDispatch(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))/'run'
        self.project = shutil.copytree(PROJECT, self.folder.parent/'project')
        self.offer = dialogue.begin(self.folder, self.project)
        dialogue.respond(self.folder,'yes',fixture=True)
        self.q = Queue(self.folder/'run.db')

    def command(self, op, *args):
        data = io.StringIO()
        with redirect_stdout(data):
            self.assertEqual(main([op,str(self.folder),*args]),0)
        return json.loads(data.getvalue())

    def advance(self):
        proposal = local(dialogue.read(self.folder/'outbox/a-1.json'), {})
        handle = self.q.submit('a', proposal)
        self.assertEqual(self.q.check('a','quality',handle)['status'],'PASS')

    def test_scope_before_confirmation_and_provenance(self):
        view = self.command('status')
        self.assertEqual(view['hierarchy']['teams']['engineering-1']['tasks'], ['a','b'])
        self.assertEqual(view['programme']['teams']['engineering-1']['verified'],0)
        first = self.q.snapshot()['events'][1]
        self.assertEqual(first['delegation']['chain'], ['chief','engineering','engineering-1'])
        self.assertIn('engineering-1',dialogue.read(self.folder/'outbox/a-1.json')['brief'])
        self.assertNotIn('test_reject_bools',dialogue.read(self.folder/'outbox/b-1.json')['brief'])
        for role in ('quality','programme','engineer-a','engineering-11',''):
            with self.assertRaises(ValueError):
                self.command('delegate',role)

    def test_scoped_restore_and_concurrent_parent(self):
        missing = self.folder/'outbox/b-1.json'
        missing.unlink()
        self.command('delegate','engineering-2')
        self.assertFalse(missing.exists())
        self.command('delegate','engineering-1')
        self.assertTrue(missing.exists())
        self.advance()
        self.command('delegate','engineering-3')
        self.assertEqual(self.q.snapshot()['tasks']['c']['attempt'],0)
        with ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda m:dispatch(self.folder, manager=m),['chief','engineering','engineering-2']))
        now = self.q.snapshot()
        self.assertEqual(now['tasks']['c']['attempt'],1)
        self.assertEqual(now['tasks']['d']['attempt'],0)
        self.assertEqual(sum(e['action']=='CLAIM' and e['task']=='c' for e in now['events']),1)

    def test_wrong_manager_cannot_claim_even_with_correct_builder(self):
        self.advance()
        before = self.q.snapshot()
        with self.assertRaisesRegex(ValueError, 'manager'):
            self.q.claim('c','engineer-c',manager='engineering-1')
        self.assertEqual(self.q.snapshot(),before)
        self.command('delegate','engineering-2')
        event = self.q.snapshot()['events'][-1]
        self.assertEqual(event['delegation']['requested_by'],'engineering-2')
        self.assertEqual(event['task'],'c')

    def test_manager_limits_provider_dispatch_and_pickup(self):
        self.advance()
        config = dict(kind='custom',model='local',adapter='tests.test_scoped_dispatch:local')
        self.assertEqual(run_wave(self.folder,config,supervisor='engineering-2'), {'c':'AWAITING_INSPECTION'})
        self.assertFalse((self.folder/'receipts/b-1.json').exists())
        self.assertEqual(run_wave(self.folder,config,supervisor='engineering-2'), {})
        self.assertEqual(run_wave(self.folder,config,supervisor='engineering-1'), {'b':'AWAITING_INSPECTION'})
        self.assertEqual(self.q.snapshot()['tasks']['d']['attempt'],0)

    def test_project_and_history_drift_stop_managed_release(self):
        self.advance()
        before = self.q.snapshot()
        path = self.project/'brief_pcm_clipping.md'
        saved = path.read_text()
        path.write_text('Changed the acceptance criteria.')
        with self.assertRaises(ValueError):
            self.command('delegate','engineering-2')
        self.assertFalse((self.folder/'outbox/c-1.json').exists())
        self.assertEqual(self.q.snapshot(), before)
        path.write_text(saved)
        (self.folder/'turns/00000001.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'history'):
            dispatch(self.folder)
        self.assertEqual(self.q.snapshot(), before)

    def test_simulated_consent_cannot_start_single_provider_transport(self):
        with patch('aura.providers._request', side_effect=AssertionError('unexpected request')) as send:
            for command, args in [('ollama',['--model','mocked']),
                                  ('propose',['--profile','local','--config',str(PROJECT.parents[2]/'aura/profiles.toml')])]:
                with self.subTest(command=command), self.assertRaisesRegex(ValueError, 'simulated approval'):
                    self.command(command,'a',*args)
            send.assert_not_called()
        self.assertNotIn('worker', self.q.snapshot()['tasks']['a'])

    def test_provider_pickup_after_drift_spends_no_request(self):
        config = self.folder/'config.toml'
        config.write_text('[profiles.fake]\nkind="custom"\nmodel="fixed"\nadapter="tests.test_scoped_dispatch:local"\n')
        (self.project/'brief_capture_frames.md').write_text('Change the frame format.')
        with self.assertRaises(ValueError):
            self.command('propose','a','--profile','fake','--config',str(config))
        self.assertFalse((self.folder/'receipts').exists())
        self.assertNotIn('worker',self.q.snapshot()['tasks']['a'])

    def test_edited_or_removed_route_fails_audit(self):
        for action in ('replace', 'drop', 'change_chain'):
            state = self.q.snapshot()
            event = state['events'][1]
            if action == 'drop':
                event.pop('delegation')
            elif action == 'replace':
                event['delegation']['requested_by'] = 'quality'
            else:
                event['delegation']['chain'].pop()
            with self.subTest(action=action), self.assertRaisesRegex(ValueError,'delegation|manager'):
                _schedule(state)
