"""Only the approved historical row worker and offline trial fixtures run here."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import row89, row810
from aura.dialogue import read
from aura.engineering import digest
from tests.test_row89 import FAILED
from tests.test_row810 import KEYS, NOTES, REVIEW, fixture
from tools.row_campaign import initialize_controls
from tools.trial810 import ReviewTrial


def prior():
    return dict(source=FAILED, required=[[0, 1], [0, 0]], observed=[[0, 1]], output=[64, 0])


class Evidence(unittest.TestCase):
    def test_public_witness_and_separating_interventions(self):
        proof = row810.review_evidence(prior())
        self.assertEqual(proof['source_sha256'], row89.SOURCE)
        self.assertEqual(proof['witnesses'], ['public'])
        self.assertEqual(proof['separates'], ['reversed', 'repeat_a', 'repeat_b'])
        self.assertEqual(proof['failures'], ['public', 'reversed', 'repeat_b'])
        self.assertEqual([r['observed'] for r in proof['rows']],
                         [[1, 0, 17, 0], [0, 1, 0, 17], [1, 1, 17, 17], [0, 0, 0, 0]])
        for row in proof['rows']:
            self.assertEqual(row['required'], [1, 1, 17, 17])
            self.assertEqual(row['rival'], [1, 0, 17, 0])
        self.assertEqual(row810.validate(prior(), REVIEW)['review_evidence_sha256'], digest(proof))

    def test_only_pinned_source_is_measured(self):
        with self.assertRaisesRegex(ValueError, 'wrong prior assignment'):
            row810.review_evidence(dict(prior(), source=FAILED + '\n'))
        with patch.object(row810, 'MARKER', 93):
            proof = row810.review_evidence(prior())
            self.assertEqual(proof['rows'][1]['observed'], [0, 1, 0, 93])
            with self.assertRaisesRegex(ValueError, 'unverified diagnosis'):
                row810.validate(prior(), REVIEW)

    def test_requests_and_handoff_unchanged(self):
        hashes = [
            'e45aad0fc28815fcf6416351045160748dc866ff80fb61f353a79dd6dbaa859a',
            'a61383559aa0743db0a8f00ceacc4c6f14c21719f5ec529f8f5e6d8f481938ef',
        ]
        bodies = [row810.request('review', prior()), row810.request('code', prior(), REVIEW)]
        self.assertEqual([sha256(body).hexdigest() for body in bodies], hashes)
        self.assertEqual(row810.select(prior(), REVIEW, KEYS), NOTES)


class TrialEvidence(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        initialize_controls(base/'history')
        for name, value in [('tools.trial87.evidence', {}), ('tools.trial89.rejection', prior()),
                            ('tools.trial810.verify_previous', None)]:
            self.enterContext(patch(name, return_value=value))
        send = self.enterContext(patch('aura.providers._request', side_effect=AssertionError))
        self.addCleanup(send.assert_not_called)
        self.job = ReviewTrial(base/'job', base, 'row', fixture=fixture, campaign=base/'history')
        self.path = self.job.root/'review_evidence.json'

    def test_proof_precedes_dispatch_and_binds_both_receipts(self):
        expected = digest(row810.review_evidence(prior()))
        seen = []
        def observe(arm, role, turn):
            seen.append((role, digest(read(self.path))))
            return REVIEW if role == 'reviewer' else {'encode_row.py': FAILED}
        self.job.fixture = observe
        report = self.job.run()
        self.assertEqual(seen, [('reviewer', expected), ('developer', expected)])
        self.assertEqual(report['rows'][-1]['decision'], 'UNCHANGED_REJECT')
        for slot in ('review', 'code'):
            receipt = read(self.job.root/'calls'/slot/'meter.json')
            self.assertEqual(receipt['review_evidence_sha256'], expected)
        self.assertEqual(read(self.job.root/'diagnosis.json')['review_evidence_sha256'], expected)
        self.assertEqual(read(self.job.root/'handoff.json'), NOTES)

    def test_changed_measurement_stops_first_dispatch(self):
        original = row810.review_evidence(prior())
        changed = dict(original, separates=[])
        with patch.object(row810, 'review_evidence', side_effect=[original, changed]):
            report = self.job.run()
        self.assertIn('review evidence changed', str(report['reason']))
        self.assertEqual(report['rows'], [])

    def test_boolean_substitution_during_review_blocks_handoff(self):
        def alter(*args):
            proof = read(self.path)
            proof['rows'][0]['observed'][0] = True
            self.path.write_text(json.dumps(proof))
            return REVIEW
        self.job.fixture = alter
        report = self.job.run()
        self.assertIn('review evidence changed', str(report['reason']))
        self.assertFalse((self.job.root/'handoff.json').exists())
        self.assertEqual(report['usage']['requests'], 1)

    def test_missing_proof_before_developer_blocks_dispatch(self):
        phase = self.job.phase
        def remove(slot, plan):
            if slot == 'code':
                self.path.unlink()
            return phase(slot, plan)
        with patch.object(self.job, 'phase', side_effect=remove):
            report = self.job.run()
        self.assertIn('missing review evidence', str(report['reason']))
        self.assertEqual(report['usage']['requests'], 1)
        self.assertFalse((self.job.root/'calls/code').exists())

    def test_changed_evidence_during_development_stops_inspection(self):
        def alter(arm, role, turn):
            if role == 'developer':
                self.path.write_text('{}')
            return fixture(arm, role, turn)
        self.job.fixture = alter
        report = self.job.run()
        self.assertIn('review evidence changed', str(report['reason']))
        self.assertEqual(report['usage']['requests'], 2)
        self.assertFalse((self.job.root/'inspection/code.json').exists())
