"""Run the real local queue and inspect read-only handoffs with a fixture provider."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from aura import manager, providers, queue_handoff as hand
from tests import test_workforce50 as demo


class SourceDelivery(unittest.TestCase):
    def setUp(self):
        f=self.fixture=demo.Workforce()
        self.addCleanup(f.doCleanups)
        f.setUp()
        _, self.q=f.start('handoff')
        self.run=self.q.path.parent

    def ready(self):
        for t in 'ab':
            self.assertEqual(self.fixture.review(self.q,t),'PASS')
        manager.dispatch(self.run)

    def test_consume_only_verified_direct_inputs(self):
        self.ready()
        path=self.run/'outbox'/'c-1.json'
        original=path.read_bytes()
        with patch.object(providers,'propose',side_effect=AssertionError('must stay offline')):
            proof=hand.prepare(self.run,'c')
            self.assertEqual(set(proof['inputs']),{'a','b'})
            self.assertEqual(hand.prepare(self.run,'c'),proof)
            view=hand.consume(self.run,'c',proof['id'])
        self.assertEqual(path.read_bytes(),original)
        self.assertEqual(view['files'],json.loads(original)['files'])
        self.assertNotIn('Manager only.',str(view))
        state=self.q.snapshot()
        self.assertNotIn('worker',state['tasks']['c'])
        contents=json.loads(view['brief'].splitlines()[-1])
        self.assertEqual(contents,{k:state['tasks'][k]['proposal']['files'] for k in 'ab'})
        self.assertNotIn('private',contents)
        with self.assertRaises(ValueError):
            hand.consume(self.run,'c','a'*64)
        self.fixture.generate(self.q,'c')
        with self.assertRaises(ValueError):
            hand.consume(self.run,'c',proof['id'])

    def test_stale_source_and_changed_saved_delivery(self):
        self.ready()
        proof=hand.prepare(self.run,'c')
        saved=self.run/'handoffs'/(proof['id']+'.json')
        content=saved.read_bytes()
        saved.write_text('{"new":"stale"}')
        with self.assertRaises(ValueError):
            hand.consume(self.run,'c',proof['id'])
        with self.assertRaises(ValueError):
            hand.prepare(self.run,'c')
        saved.write_bytes(content)
        (self.run/'receipts'/'a-1.json').unlink()
        with self.assertRaises((ValueError,OSError)):
            hand.consume(self.run,'c',proof['id'])
        self.assertNotIn('worker',self.q.snapshot()['tasks']['c'])

    def test_no_release_without_dependencies_and_matching_active_packet(self):
        manager.dispatch(self.run)
        for t in ('a','c'):
            with self.assertRaises(ValueError):
                hand.prepare(self.run,t)
        self.ready()
        ident=hand.prepare(self.run,'c')['id']
        (self.run/'outbox'/'c-1.json').write_text('{}')
        stream=io.StringIO()
        with redirect_stdout(stream):
            self.assertEqual(hand.main(['consume',str(self.run),'c',ident]),2)
        self.assertEqual(json.loads(stream.getvalue())['status'],'WITHHELD')
        self.assertNotIn('files',stream.getvalue())

    def test_cancelled_or_reassigned_consumer_is_ineligible(self):
        self.ready()
        ident=hand.prepare(self.run,'c')['id']
        self.fixture.switch('different')
        with self.assertRaises(ValueError):
            hand.consume(self.run,'c',ident)

    def test_evidence_is_metadata_only_and_deadline_applies_at_consumption(self):
        self.ready()
        until=self.q.snapshot()['tasks']['c']['until']
        with patch.object(hand,'Queue',return_value=self.q), patch.object(
                self.q,'clock',side_effect=[until-1,until-1,until]):
            with self.assertRaisesRegex(ValueError,'lease expired'):
                hand.prepare(self.run,'c')
        path,=(self.run/'handoffs').glob('*.json')
        data=json.loads(path.read_bytes())
        self.assertNotIn('files',data)
        for entry in data['dependencies'].values():
            self.assertEqual(set(entry),{'candidate','check','receipt'})
        with patch.object(hand,'Queue',return_value=self.q), patch.object(
                self.q,'clock',side_effect=[until-1]*3+[until]):
            with self.assertRaisesRegex(ValueError,'lease expired'):
                hand.consume(self.run,'c',data['id'])

    def test_conflicting_output_or_pending_question_blocks_delivery(self):
        self.ready()
        ident=hand.prepare(self.run,'c')['id']
        for folder in ('proposals','receipts'):
            path=self.run/folder/'c-1.json'
            path.write_text('{}')
            with self.assertRaisesRegex(ValueError,'already exists'):
                hand.consume(self.run,'c',ident)
            with self.assertRaisesRegex(ValueError,'already exists'):
                hand.prepare(self.run,'c')
            path.unlink()
        with patch.object(hand,'pending',return_value=True):
            with self.assertRaisesRegex(ValueError,'pending question'):
                hand.consume(self.run,'c',ident)

    def test_unreadable_queue_produces_withheld_status(self):
        bad=self.run.parent/'invalid'
        bad.mkdir()
        for data in (None,b'unreadable'):
            if data:
                (bad/'run.db').write_bytes(data)
            stream=io.StringIO()
            with redirect_stdout(stream):
                self.assertEqual(hand.main(['prepare',str(bad),'c']),2)
            self.assertEqual(json.loads(stream.getvalue())['status'],'WITHHELD')
