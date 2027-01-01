"""Exercise actual workforce pickup, provider input, independent checks and audit offline."""
import json
import unittest
from unittest.mock import patch

from aura import allocate, dialogue, manager, providers, queue_handoff, worker, workforce
from aura.audit import audit
from aura.design import design
from aura.engineering import digest
from aura.progress import progress
from tests import test_workforce50 as demo


class LiveSource(unittest.TestCase):
    def setUp(self):
        f = self.fixture = demo.Workforce()
        self.addCleanup(f.doCleanups)
        f.setUp()
        design_spec = dialogue.read(demo.SOURCE / 'design.json')
        design_spec['routing'] = dict(needs={row['module']:['counting'] for row in design_spec['contracts']})
        with workforce.connection(f.store) as db:
            self.spec = allocate.prepare(db, demo.PROJECT, design_spec)
        self.spec['management']['verified_source'] = True

    def start(self):
        with patch.object(self.fixture, 'prepare', return_value=self.spec):
            self.project, self.q = self.fixture.start('live')
        self.root = self.q.path.parent
        for name in 'ab':
            self.assertEqual(self.fixture.review(self.q, name), 'PASS')
            self.assertNotIn('guide_ref', dialogue.read(self.root/'receipts'/(name+'-1.json')))
        manager.dispatch(self.root)

    def test_delivery_and_independent_replay(self):
        self.start()
        proof = queue_handoff.prepare(self.root, 'c')
        expected = queue_handoff.consume(self.root, 'c', proof['id'])
        outbox = self.root/'outbox'/'c-1.json'
        original = outbox.read_bytes()
        with patch.object(providers, '_custom', wraps=providers._custom) as sent:
            answer = self.fixture.generate(self.q, 'c')
        self.assertEqual(sent.call_count, 1)
        self.assertEqual(sent.call_args.args[0], expected)
        self.assertEqual(outbox.read_bytes(), original)
        self.assertEqual(expected['files'], json.loads(original)['files'])
        self.assertNotIn('Manager only.', str(expected))
        receipt = dialogue.read(self.root/'receipts'/'c-1.json')
        self.assertEqual(receipt['packet'], digest(json.loads(original)))
        self.assertEqual(receipt['guide_ref'], proof['id'])
        self.assertEqual(receipt['guided_packet'], digest(expected))
        info = progress(self.root)['tasks']['c']
        self.assertEqual(info['verified_source'], proof['id'])
        self.assertNotIn('coaching', info)
        self.assertNotIn('sources', json.dumps(info))
        handoff_path = self.root/'handoffs'/(proof['id']+'.json')
        proof_bytes = handoff_path.read_bytes()
        handoff_path.unlink()
        self.assertIn('c', progress(self.root)['supervision']['evidence_gaps'])
        with self.assertRaisesRegex(ValueError, 'handoff missing or changed'):
            self.q.submit('c', answer, worker='provider-c')
        handoff_path.write_bytes(proof_bytes)
        receipt_path = self.root/'receipts'/'c-1.json'
        original_receipt = receipt_path.read_bytes()
        receipt_path.write_text(json.dumps(dict(receipt, guided_packet=receipt['packet'])))
        with self.assertRaises(ValueError):
            self.q.submit('c', answer, worker='provider-c')
        receipt_path.write_bytes(original_receipt)
        token = self.q.submit('c', answer, worker='provider-c')
        with self.assertRaises(ValueError):
            self.q.check('c', 'provider-c', token)
        self.assertEqual(self.q.check('c', 'quality', token)['status'], 'PASS')
        self.assertEqual(self.q.join('quality')['status'], 'PASS')
        manager.export(self.root)
        self.assertEqual(audit(self.project, self.root, rerun=True)['consistency'], 'PASS')
        evidence = self.root/'evidence.json'
        original_evidence = evidence.read_bytes()
        # Even a matching re-sealed coaching digest must not replace producer source.
        altered = json.loads(original_evidence)
        rows = altered['coaching']['c']
        rows['verified_source']['sources']['a'] = {'build_log.py': 'return 0'}
        altered['tasks']['c']['coaching_digest'] = digest(rows)
        evidence.write_text(json.dumps(altered))
        with self.assertRaisesRegex(ValueError, 'verified source history changed'):
            audit(self.project, self.root)
        evidence.write_bytes(original_evidence)
        # Nor may an edited receipt that matches the saved receipt ID downgrade the packet.
        altered = json.loads(original_evidence)
        downgraded = dict(receipt, guided_packet=receipt['packet'])
        altered['tasks']['c']['receipt_id'] = digest(downgraded)
        receipt_path.write_text(json.dumps(downgraded))
        evidence.write_text(json.dumps(altered))
        with self.assertRaisesRegex(ValueError, 'advice changed'):
            audit(self.project, self.root)
        evidence.write_bytes(original_evidence)
        receipt_path.write_bytes(original_receipt)
        (self.root/'handoffs'/(proof['id']+'.json')).write_text('{}')
        for operation in (lambda: audit(self.project, self.root), lambda: manager.export(self.root)):
            with self.assertRaisesRegex(ValueError, 'handoff missing or changed'):
                operation()

    def test_automatic_pickup_rejects_changed_proof_before_request(self):
        self.start()
        def tamper():
            path, = (self.root/'handoffs').glob('*.json')
            path.write_text('{}')
        path = self.root/'proposals'/'c-1.json'
        with patch.object(providers, 'propose', side_effect=AssertionError('must not send')):
            with self.assertRaisesRegex(ValueError, 'handoff missing or changed'):
                worker.generate(self.q, self.q.snapshot(), 'c', self.fixture.config, path,
                                profile=demo.MEMBER, on_pickup=tamper)
        self.assertFalse(path.exists())
        self.assertEqual(dialogue.read(self.root/'receipts'/'c-1.json')['status'], 'REQUEST_FAILED')

    def test_expiry_after_pickup_prevents_request(self):
        self.start()
        snapshot = self.q.snapshot()
        until = snapshot['tasks']['c']['until']
        def expire():
            self.q.clock = lambda: until
        path = self.root/'proposals'/'c-1.json'
        with patch.object(providers, 'propose', side_effect=AssertionError('must not send')):
            with self.assertRaisesRegex(ValueError, 'stale source handoff'):
                worker.generate(self.q, snapshot, 'c', self.fixture.config, path,
                                profile=demo.MEMBER, on_pickup=expire)
        self.assertFalse(path.exists())
        self.assertEqual(self.q.snapshot()['tasks']['c']['state'], 'BLOCKED')

    def test_prerequisite_receipt_checked_again_after_pickup(self):
        self.start()
        def change():
            (self.root/'receipts'/'a-1.json').write_text('{}')
        path = self.root/'proposals'/'c-1.json'
        with patch.object(providers, 'propose', side_effect=AssertionError('must not send')):
            with self.assertRaises((KeyError, ValueError)):
                worker.generate(self.q, self.q.snapshot(), 'c', self.fixture.config, path,
                                profile=demo.MEMBER, on_pickup=change)
        self.assertFalse(path.exists())

    def test_default_worker_keeps_original_packet(self):
        del self.spec['management']['verified_source']
        self.start()
        with patch.object(providers, '_custom', wraps=providers._custom) as sent:
            self.fixture.generate(self.q, 'c')
        self.assertEqual(sent.call_args.args[0], dialogue.read(self.root/'outbox'/'c-1.json'))
        self.assertFalse((self.root/'handoffs').exists())
        self.assertNotIn('guided_packet', dialogue.read(self.root/'receipts'/'c-1.json'))

    def test_flag_requires_local_delegation(self):
        spec = self.spec
        spec['management']['verified_source'] = 1
        with self.assertRaisesRegex(ValueError, 'explicit local workforce'):
            design(spec)
        spec['management']['verified_source'] = True
        profile = spec['routing']['profiles'][demo.MEMBER]
        profile['kind'] = 'openai'
        frozen = spec['management']['workforce']
        frozen['routing_id'] = digest(spec['routing'])
        frozen['seal'] = digest({k:v for k,v in frozen.items() if k!='seal'})
        with self.assertRaisesRegex(ValueError, 'explicit local workforce'):
            design(spec)
        profile['kind'] = 'custom'
        frozen['routing_id'] = digest(spec['routing'])
        frozen['seal'] = digest({k:v for k,v in frozen.items() if k!='seal'})
        del spec['delegation']
        with self.assertRaisesRegex(ValueError, 'explicit local workforce'):
            design(spec)
