"""Held-out examples for the four-channel capture contract."""
import unittest

from pulses import windows


class Scalar(int):
    pass


class Edges(unittest.TestCase):
    def test_initial_low_and_zero_tick(self):
        self.assertEqual(windows([(0, 3, 0), (0, 0, 1), (9, 0, 0)], 10), [(0, 9, 0)])

    def test_repeated_high_retains_first_rise(self):
        self.assertEqual(windows([(2, 1, 1), (7, 1, 1), (10, 1, 0), (11, 1, 0)], 13),
                         [(2, 10, 1)])

    def test_unrelated_channels_advance_one_clock(self):
        events = [(250, 0, 1), (105, 1, 0), (210, 2, 0), (5, 3, 1)]
        self.assertEqual(windows(events, 45), [(250, 557, 0), (517, 557, 3)])

    def test_maximum_gap_including_stop(self):
        self.assertEqual(windows([(255, 3, 1), (126, 3, 1)], 253), [(255, 509, 3)])

    def test_stop_after_wrap_closes_pending_only(self):
        self.assertEqual(windows([(248, 2, 1), (252, 1, 1), (254, 2, 0)], 1),
                         [(248, 254, 2), (252, 257, 1)])

    def test_equal_time_edges_preserve_capture_order(self):
        events = [(22, 0, 1), (22, 0, 0), (22, 1, 0), (22, 1, 1), (23, 3, 1)]
        self.assertEqual(windows(events, 23), [(22, 23, 1)])

    def test_adjacent_intervals_remain_distinct(self):
        events = [(20, 1, 1), (25, 1, 0), (25, 1, 1), (30, 1, 0)]
        self.assertEqual(windows(events, 30), [(20, 25, 1), (25, 30, 1)])

    def test_lexicographic_order_including_ties(self):
        events = [(9, 2, 1), (9, 3, 1), (9, 0, 1), (10, 1, 1),
                  (11, 1, 0), (12, 3, 0), (12, 0, 0)]
        self.assertEqual(windows(events, 17), [(9, 12, 0), (9, 12, 3), (9, 17, 2), (10, 11, 1)])

    def test_output_shape_and_scalar_types(self):
        result = windows([(0, 1, 1)], 1)
        self.assertEqual(result, [(0, 1, 1)])
        self.assertIs(type(result), list)
        self.assertIs(type(result[0]), tuple)
        for field in result[0]:
            self.assertIs(type(field), int)

    def test_no_in_place_edit(self):
        events = [(254, 2, 1), (1, 1, 1), (1, 2, 0)]
        before = events.copy()
        windows(events, 2)
        self.assertEqual(events, before)


class Validation(unittest.TestCase):
    def test_malformed_capture_or_event(self):
        malformed = [None, (), {}, 'abc', ((0, 0, 0),), [None], [[0, 0, 1]],
                     [()], [(0, 1)], [(1, 2, 3, 4)], ['001'], [{0: 0, 1: 1, 2: 0}]]
        for case, events in enumerate(malformed):
            with self.subTest(case=case), self.assertRaises(ValueError):
                windows(events, 1)

    def test_exact_scalar_types(self):
        for index in range(4):
            for bad in (False, True, 1.0, '1', None, Scalar(1)):
                with self.subTest(field=index, kind=type(bad).__name__, value=bad):
                    t, ch, bit, stop = [bad if j == index else v
                                        for j, v in enumerate((0, 0, 1, 2))]
                    with self.assertRaises(ValueError):
                        windows([(t, ch, bit)], stop)

    def test_out_of_range_fields(self):
        for field, upper in enumerate((256, 4, 2, 256)):
            for value in (-1, upper):
                with self.subTest(field=field, value=value):
                    t, ch, bit, stop = [value if j == field else v
                                        for j, v in enumerate((0, 0, 1, 2))]
                    with self.assertRaises(ValueError):
                        windows([(t, ch, bit)], stop)

    def test_empty_capture_still_validates_stop(self):
        self.assertEqual(windows([], 255), [])
        with self.assertRaises(ValueError):
            windows([], 256)

    def test_ambiguous_or_backward_gap(self):
        for gap in (128, 129, 255):
            tick = (201 + gap) % 256
            for end in (False, True):
                with self.subTest(gap=gap, stop=end):
                    events = [(201, 2, 0)]
                    if not end:
                        events.append((tick, 0, 0))
                    with self.assertRaises(ValueError):
                        windows(events, tick)

    def test_late_invalid_event_preserves_capture(self):
        events = [(222, 2, 1), (2, 2, 0), (6, 3, 1), (6, 4, 0)]
        before = events.copy()
        with self.assertRaises(ValueError):
            windows(events, 12)
        self.assertEqual(events, before)
