"""Independent component checks for the ordered DMA descriptor contract."""
import unittest

from dma_plan import plan


class Index(int):
    """An integer subclass is outside the exact built-in input contract."""


class Descriptors(unittest.TestCase):
    def test_empty_and_zero_spans_preserve_head(self):
        for spans in ([], [(0, 0)], [(0, 0), (8191, 0), (2, 0)]):
            with self.subTest(spans=spans):
                self.assertEqual(plan(spans, 12, 3, 2), ([], 2))

    def test_drop_empty_before_merging(self):
        spans = [(10, 2), (9000, 0), (12, 1), (13, 3), (0, 0)]
        self.assertEqual(plan(spans, 6, 1, 0), ([(0, 10, 6, True)], 0))

    def test_merge_before_greedy_cut(self):
        spans = [(20, 3), (23, 2), (25, 4), (29, 1)]
        self.assertEqual(plan(spans, 6, 3, 1), (
            [(1, 20, 6, False), (2, 26, 4, True)], 0))

    def test_overlap_repeat_and_reverse_order(self):
        spans = [(9, 5), (8, 3), (8, 3), (0, 1), (14, 3)]
        self.assertEqual(plan(spans, 64, 8, 2), (
            [(2, 9, 5, False), (3, 8, 3, False), (4, 8, 3, False),
             (5, 0, 1, False), (6, 14, 3, True)], 7))

    def test_page_end_and_next_aligned_start(self):
        self.assertEqual(plan([(4095, 1), (4096, 4096), (8192, 1)], 9000, 4, 3), (
            [(3, 4095, 1, False), (0, 4096, 4096, False), (1, 8192, 1, True)], 2))

    def test_limit_restarts_at_page_boundary(self):
        self.assertEqual(plan([(4089, 20)], 5, 6, 0), (
            [(0, 4089, 5, False), (1, 4094, 2, False), (2, 4096, 5, False),
             (3, 4101, 5, False), (4, 4106, 3, True)], 5))

    def test_exact_capacity_wraps_and_sets_one_last_flag(self):
        self.assertEqual(plan([(30, 2), (40, 1), (98, 2)], 1, 5, 3), (
            [(3, 30, 1, False), (4, 31, 1, False), (0, 40, 1, False),
             (1, 98, 1, False), (2, 99, 1, True)], 3))

    def test_output_types_including_boolean_marker(self):
        result = plan([(0, 2)], 1, 3, 1)
        self.assertIsInstance(result, tuple)
        entries, next_head = result
        self.assertIsInstance(entries, list)
        self.assertEqual(len(entries), 2)
        self.assertIs(type(next_head), int)
        for i, entry in enumerate(entries):
            self.assertIsInstance(entry, tuple)
            self.assertEqual(tuple(map(type, entry)), (int, int, int, bool))
            self.assertIs(entry[3], i == 1)

    def test_large_byte_addresses_do_not_lose_precision(self):
        boundary = 2 ** 72
        self.assertEqual(plan([(boundary - 1, 2), (boundary + 1, 3)], 9, 4, 1), (
            [(1, boundary - 1, 1, False), (2, boundary, 4, True)], 3))

    def test_input_order_and_values_not_mutated(self):
        spans = [(5100, 3), (9, 0), (5103, 1), (1, 2)]
        before = spans.copy()
        plan(spans, 3, 7, 0)
        self.assertEqual(spans, before)


class Rejections(unittest.TestCase):
    def test_scalar_types(self):
        for i in range(5):
            for bad in (True, False, 1.0, Index(1), None, '1'):
                values = [1, 1, 10, 3, 0]
                values[i] = bad
                with self.subTest(field=i, kind=type(bad).__name__, value=bad):
                    with self.assertRaises(ValueError):
                        plan([tuple(values[:2])], *values[2:])

    def test_invalid_configuration_even_for_empty_batch(self):
        for settings in [(0, 1, 0), (-1, 1, 0), (1, 0, 0), (1, -1, 0),
                         (1, 2, -1), (1, 2, 2), (1, 2, 3)]:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                plan([], *settings)

    def test_invalid_span_including_ignored_zero(self):
        for pair in [(-1, 1), (2, -1), (-2, 0), (True, 0), (0, False)]:
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                plan([(30, 1), pair], 2, 4, 1)

    def test_bad_late_span_precedes_overflow(self):
        spans = [(4000, 200), (10, 2), (0, -1)]
        before = spans.copy()
        with self.assertRaises(ValueError):
            plan(spans, 1, 1, 0)
        self.assertEqual(spans, before)

    def test_reject_over_capacity_without_partial_writes(self):
        for spans, limit in [([(4095, 4098)], 9000), ([(7, 5)], 2),
                             ([(11, 1), (13, 1), (15, 1)], 8)]:
            before = spans.copy()
            with self.subTest(spans=spans):
                with self.assertRaises(OverflowError):
                    plan(spans, limit, 2, 1)
                self.assertEqual(spans, before)
