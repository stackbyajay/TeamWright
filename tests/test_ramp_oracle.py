"""Control checks for the local gain-ramp evidence. No provider is involved."""
import json
from unittest import TestCase
from unittest.mock import patch

from aura.qualification import clearing
from aura.ramp_oracle import _vectors, compare, oracle
from examples.gain_slew.starter import ramp as starter


class RampReference(TestCase):
    def test_empty_returns_new_list(self):
        seq = []
        out = oracle(4, seq, 2, 3)
        self.assertEqual(out, [])
        self.assertIsNot(seq, out)

    def test_arrival_discards_unused_fraction(self):
        args = (0, [1, 1, 5, 5], 2, 3)
        self.assertEqual(starter(*args), [0, 1, 2, 2])
        self.assertEqual(oracle(*args), [0, 1, 1, 2])
        self.assertEqual(oracle(0, [-1, -5], 3, 2), [-1, -2])

    def test_direction_reversal_keeps_unsatisfied_fraction(self):
        self.assertEqual(oracle(0, [3, -3, 3, -3], 1, 2), [0, -1, -1, -2])

    def test_idle_discards_credit(self):
        self.assertEqual(oracle(0, [8, 0, 8, 8], 2, 3), [0, 0, 0, 1])

    def test_whole_and_fractional_surplus_is_discarded(self):
        self.assertEqual(oracle(0, [1, 10, 10], 7, 2), [1, 4, 8])

    def test_exact_large_arithmetic(self):
        a = 2**65
        self.assertEqual(oracle(a, [0, 0], a-1, a), [a, a-1])

    def test_vectors_are_unique(self):
        self.assertEqual(len(set(_vectors())), 62496)

    def test_exhaustive_oracle_control(self):
        report = compare(oracle, starter)
        self.assertTrue(clearing(report))
        self.assertEqual(report['tests'], 62496)
        self.assertEqual(report['original_passes'], 58438)
        self.assertEqual(report['original_failures'], 4058)
        self.assertEqual(report['fixed'], 4058)
        self.assertEqual(report['examples'], [])


class ComparisonControls(TestCase):
    def setUp(self):
        self.rows = [(0, (), 1, 1), (0, (1,), 1, 1), (0, (1, 5), 3, 2)]
        self.enterContext(patch('aura.ramp_oracle._vectors', return_value=self.rows))

    def test_unchanged_is_reproducible_and_fails(self):
        result = compare(starter, starter)
        self.assertFalse(clearing(result))
        self.assertEqual((result['fixed'], result['remaining'], result['regressions']), (0, 1, 0))
        self.assertEqual(result, compare(starter, starter))
        self.assertEqual(result, json.loads(json.dumps(result)))

    def test_regression_blocks_otherwise_perfect_repair(self):
        def regression(a, xs, n, d):
            return oracle(a, xs, n, d) if xs else [0]
        result = compare(regression, starter)
        self.assertFalse(clearing(result))
        self.assertEqual((result['fixed'], result['remaining'], result['regressions']), (1, 0, 1))

    def test_mutation_isolated_even_if_bool_equals_integer(self):
        def mutate(a, xs, n, d):
            out = oracle(a, xs, n, d)
            if xs:
                xs[0] = True
            return out
        result = compare(mutate, starter)
        self.assertFalse(clearing(result))
        self.assertEqual(result['mutations'], 2)
        self.assertEqual(self.rows[1][1], (1,))
        self.assertTrue(clearing(compare(oracle, starter)))

    def test_returning_input_or_cached_list_is_invalid(self):
        def recycled(a, xs, n, d, cache=[]):
            cache[:] = oracle(a, xs, n, d)
            return cache
        for fn in (lambda a, xs, n, d: xs, recycled):
            with self.subTest(fn=fn):
                report = compare(fn, starter)
                self.assertFalse(clearing(report))
                self.assertEqual(report['examples'][0]['reason'], 'aliased_list')

    def test_exact_plain_types(self):
        for fn, failures in ((lambda *args: (), 3), (lambda a, xs, n, d: [True for x in xs], 2)):
            with self.subTest(fn=fn):
                result = compare(fn, starter)
                self.assertFalse(clearing(result))
                self.assertEqual(result['wrong_types'], failures)

    def test_exceptions_and_mutations_count_each_input_once(self):
        def broken(a, xs, n, d):
            xs.append(1)
            raise ValueError('bad input')
        result = compare(broken, starter)
        self.assertFalse(clearing(result))
        self.assertEqual((result['exceptions'], result['mutations'], result['candidate_failures']), (3, 3, 3))

    def test_no_green_baseline(self):
        with self.assertRaisesRegex(ValueError, 'no reproducible failure'):
            compare(oracle, oracle)
