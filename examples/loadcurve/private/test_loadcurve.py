"""Held-out load profiles, result ownership and strict input validation."""
import unittest

from loadcurve import loadcurve


class Profiles(unittest.TestCase):
    def test_repeated_identical_record(self):
        job = (4, 15, 7)
        self.assertEqual(loadcurve([job] * 5), [(4, 15, 35)])

    def test_shared_stop_with_continuing_work(self):
        jobs = [(2, 7, 6), (0, 9, 3), (4, 7, 1)]
        self.assertEqual(loadcurve(jobs), [(0, 2, 3), (2, 4, 9), (4, 7, 10), (7, 9, 3)])

    def test_swap_inside_long_job(self):
        jobs = [(2, 6, 3), (6, 10, 3), (0, 12, 8)]
        self.assertEqual(loadcurve(jobs), [(0, 2, 8), (2, 10, 11), (10, 12, 8)])

    def test_simultaneous_redistribution(self):
        jobs = [(-3, 0, 2), (0, 6, 6), (-3, 0, 5), (0, 6, 1)]
        self.assertEqual(loadcurve(jobs), [(-3, 6, 7)])

    def test_many_changes_with_net_drop(self):
        jobs = [(0, 4, 5), (4, 6, 1), (1, 4, 3), (4, 8, 2), (2, 9, 1)]
        self.assertEqual(loadcurve(jobs), [(0, 1, 5), (1, 2, 8), (2, 4, 9),
                                          (4, 6, 4), (6, 8, 3), (8, 9, 1)])

    def test_chained_adjacency_and_gap(self):
        jobs = [(3, 4, 1), (6, 9, 1), (0, 2, 1), (2, 3, 1), (5, 6, 1)]
        self.assertEqual(loadcurve(jobs), [(0, 4, 1), (5, 9, 1)])

    def test_nonadjacent_repeated_total(self):
        jobs = [(1, 6, 2), (2, 4, 4), (7, 10, 2)]
        self.assertEqual(loadcurve(jobs), [(1, 2, 2), (2, 4, 6), (4, 6, 2), (7, 10, 2)])

    def test_negative_times_and_crossing_zero(self):
        jobs = [(-4, 4, 2), (-7, -2, 6), (-10, -9, 1)]
        self.assertEqual(loadcurve(jobs), [(-10, -9, 1), (-7, -4, 6), (-4, -2, 8), (-2, 4, 2)])

    def test_integer_precision_and_sparse_timeline(self):
        t, w = 2 ** 80, 2 ** 95 + 1
        jobs = [(t, t + 1, w), (-t, t + 4, 7)]
        self.assertEqual(loadcurve(jobs), [(-t, t, 7), (t, t + 1, w + 7), (t + 1, t + 4, 7)])

    def test_keyword_and_exact_result_types(self):
        result = loadcurve(jobs=[(1, 2, 1), (0, 3, 1)])
        self.assertIs(type(result), list)
        self.assertEqual(result, [(0, 1, 1), (1, 2, 2), (2, 3, 1)])
        for span in result:
            self.assertIs(type(span), tuple)
            for field in span:
                self.assertIs(type(field), int)

    def test_input_order_and_fresh_lists(self):
        for original in ([], [(6, 7, 2)], [(4, 6, 2), (1, 3, 7)]):
            jobs = original.copy()
            first = loadcurve(jobs)
            self.assertEqual(jobs, original)
            second = loadcurve(jobs)
            self.assertIs(type(first), list)
            self.assertIsNot(first, jobs)
            self.assertIsNot(first, second)
            first.append((7, 9, 8))
            self.assertEqual(second, sorted(original))
            self.assertEqual(jobs, original)


class Invalid(unittest.TestCase):
    def test_outer_container(self):
        for invalid in (None, (), {}, '', set(), iter([(1, 2, 3)]), ((1, 2, 3),)):
            with self.assertRaises(ValueError):
                loadcurve(invalid)

    def test_subclasses(self):
        class Schedule(list):
            pass

        class Record(tuple):
            pass

        class Count(int):
            pass

        for jobs in (Schedule(), [Record((0, 4, 1))], [(Count(0), 4, 1)],
                     [(0, Count(4), 1)], [(0, 4, Count(1))]):
            with self.assertRaises(ValueError):
                loadcurve(jobs)

    def test_bad_records_and_arity(self):
        for item in (None, 7, '123', [0, 1, 2], (), (1,), (0, 1), (0, 1, 2, 3)):
            with self.assertRaises(ValueError):
                loadcurve([item])

    def test_booleans_in_each_position(self):
        for item in ((False, 2, 1), (-1, True, 2), (0, 2, True)):
            with self.assertRaises(ValueError):
                loadcurve([item])

    def test_noninteger_fields(self):
        for index in range(3):
            for value in (1.0, None, '1', b'1', [], {}):
                item = [0, 2, 3]
                item[index] = value
                with self.assertRaises(ValueError):
                    loadcurve([tuple(item)])

    def test_empty_or_reversed_interval(self):
        for item in ((0, 0, 1), (-2, -2, 3), (3, -4, 1)):
            with self.assertRaises(ValueError):
                loadcurve([item])

    def test_late_invalid_job_preserves_schedule(self):
        for item in ((1, 4, -3), (2, 3, 0), [1, 2, 1]):
            jobs = [(5, 7, 3), (-2, 5, 1), item]
            with self.assertRaises(ValueError):
                loadcurve(jobs)
            self.assertEqual(jobs, [(5, 7, 3), (-2, 5, 1), item])
            if type(item) is list:
                self.assertEqual(item, [1, 2, 1])
