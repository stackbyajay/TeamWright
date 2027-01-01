"""Controls for evidence collection and read-only diagnosis."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from aura.evidence_review import compare, measure
from tools import review_evidence


def sample(**updates):
    params = dict(case='fixture', source='reviewed source', contract='all values below 2',
                  probes={'example': 2, 'A': 0, 'B': 3},
                  observe=lambda n: int(n <= 2), required=lambda n: int(n < 2),
                  rival=lambda n: 1)
    return measure(**dict(params, **updates))


CHECKS = dict(mechanism=True, no_edit=True, consistent=True)
GOOD = dict(line=3, cause='admitted equality', actual=[1, 0], expected=[1, 0], distinguishes='B')


class Measurements(unittest.TestCase):
    def test_shared_witness_and_unique_probe(self):
        record = sample()
        self.assertEqual(record['witnesses'], ['example'])
        self.assertEqual(record['failures'], ['example'])
        self.assertEqual(record['separates'], ['B'])

    def test_refuse_ambiguous_rival(self):
        with self.assertRaisesRegex(ValueError, 'inconclusive'):
            sample(rival=lambda x: int(x <= 2))

    def test_refuse_disputed_reference_or_missing_failure(self):
        with self.assertRaisesRegex(ValueError, 'missing failure'):
            sample(required=lambda x: int(x <= 2))
        with self.assertRaisesRegex(ValueError, 'missing failure'):
            sample(rival=lambda x: 0)

    def test_malformed_inputs(self):
        for params in (dict(case=' '), dict(source=''), dict(contract=None), dict(observe=None),
                       dict(probes={'x': 1}), dict(probes={'x': 1, 'y': 1}),
                       dict(probes={'x': None, 'y': 2}), dict(probes={1: 1, 'B': 2})):
            with self.subTest(params=params), self.assertRaises(ValueError):
                sample(**params)

    def test_bad_result_values(self):
        for value in (True, None, 1.0, '1', [], [True], [0.0], [0]):
            for role in ('observe', 'required', 'rival'):
                with self.subTest(role=role, value=value), self.assertRaises(ValueError):
                    sample(**{role: lambda x: value})

    def test_reject_mutated_input(self):
        inputs = {'first': [0], 'later': [1]}
        with self.assertRaisesRegex(ValueError, 'mutated'):
            sample(probes=inputs, observe=lambda x: x.pop())
        self.assertEqual(inputs, {'first': [0], 'later': [1]})

    def test_reverse_order_disagreement(self):
        for field in ('observe', 'required', 'rival'):
            seq = iter(range(6))
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, 'unstable'):
                sample(**{field: lambda x: next(seq)})

    def test_vector_length_mismatch(self):
        with self.assertRaisesRegex(ValueError, 'shapes'):
            sample(observe=lambda x: [1], required=lambda x: [1, 2], rival=lambda x: [0])

    def test_pcm_five_channel_confirmation(self):
        with patch('aura.providers._request', side_effect=AssertionError):
            demo = review_evidence.pcm()
        self.assertEqual(demo['evidence']['separates'], ['contrast'])
        self.assertEqual(demo['finding']['matches'], ['sample_offset'])
        self.assertEqual(demo['confirmation']['channels'], 5)
        self.assertIs(demo['permit_write'], False)

    def test_failed_confirmation(self):
        measure_pcm = review_evidence.measure82.measure
        def inconsistent(files, samples, channels):
            row = measure_pcm(files, samples, channels)
            if channels == 5:
                row['observed'] = deepcopy(row['frames'])
            return row
        with patch.object(review_evidence.measure82, 'measure', inconsistent):
            with self.assertRaisesRegex(ValueError, 'width disagrees'):
                review_evidence.pcm()


class Decision(unittest.TestCase):
    def decide(self, checks=CHECKS, **changes):
        return compare(sample(), sample, dict(GOOD, **changes), line=3, checks=checks)

    def test_correct_answer_can_only_reach_owner(self):
        row = self.decide()
        self.assertEqual(row['decision'], 'OWNER_REVIEW')
        self.assertTrue(row['supported'])
        self.assertIs(row['permit_write'], False)
        self.assertNotIn('cause', row)

    def test_factual_letter_with_wrong_reason(self):
        row = self.decide(actual=[1, 1])
        self.assertTrue(row['choice_ok'])
        self.assertFalse(row['supported'])
        self.assertEqual(row['predicted_separates'], [])
        self.assertIn('choice_conflicts_with_predictions', row['reasons'])
        self.assertEqual(row['decision'], 'ESCALATE')

    def test_wrong_letter_despite_good_outputs(self):
        row = self.decide(distinguishes='A')
        self.assertEqual(row['reasons'], ['choice_conflicts_with_predictions', 'distinguishes'])

    def test_wrong_contract_alone_blocks(self):
        row = self.decide(expected=[0, 0])
        self.assertEqual(row['reasons'], ['A.required'])
        self.assertEqual(row['decision'], 'ESCALATE')

    def test_each_semantic_failure_blocks(self):
        for field in CHECKS:
            row = self.decide(checks=dict(CHECKS, **{field: False}))
            self.assertEqual(row['reasons'], [field])
            self.assertEqual(row['decision'], 'ESCALATE')
        self.assertEqual(self.decide(line=2)['reasons'], ['line'])

    def test_untrusted_extra_fields_and_coercion(self):
        for bad in (dict(line=True), dict(actual=[1, False]), dict(expected=[1, 0, 1]),
                    dict(expected=[1, 0.0]), dict(cause=''), dict(distinguishes='C'),
                    dict(checks={}), dict(checks=dict(CHECKS, consistent=1)),
                    dict(permit_write=True), dict(solution='edit')):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.decide(**bad)

    def test_same_object_or_changed_proof_stops(self):
        row = sample()
        for other in (row, sample(source='changed'), sample(contract='other')):
            with self.assertRaisesRegex(ValueError, 'stale'):
                compare(row, lambda: other, GOOD, line=3, checks=CHECKS)

    def test_ambiguous_choice_rejected(self):
        def multiple():
            return sample(rival=lambda x: int(x != 0))
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            compare(multiple(), multiple, GOOD, line=3, checks=CHECKS)
