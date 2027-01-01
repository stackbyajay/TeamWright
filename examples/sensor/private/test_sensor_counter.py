"""Exercise the wrap boundary independently of the missing-range module."""
import random
import unittest

from sensor_counter import unwrap


class Counter(unittest.TestCase):
    def test_empty_result_is_fresh(self):
        readings = []
        result = unwrap(readings)
        self.assertEqual(result, [])
        self.assertIsNot(result, readings)
        self.assertIsNot(result, unwrap([]))

    def test_first_value_has_no_synthetic_origin(self):
        for first in (0, 1, 32768, 65535):
            self.assertEqual(unwrap([first, first, first]), [first])

    def test_payload_and_result_do_not_alias(self):
        source = [65499, 65535, 3, 3, 4]
        result = unwrap(source)
        self.assertEqual(source, [65499, 65535, 3, 3, 4])
        self.assertEqual(result, [65499, 65535, 65539, 65540])
        self.assertTrue(all(type(x) is int for x in result))
        result.clear()
        self.assertEqual(source, [65499, 65535, 3, 3, 4])

    def test_threshold_on_either_side_of_wrap(self):
        for first in (0, 32768, 51768, 65535):
            for distance in (1, 32766, 32767, 32768, 32769, 65535):
                raw = (first + distance) % 65536
                expected = [first, first + distance] if distance < 32768 else [first]
                self.assertEqual(unwrap([first, raw]), expected, (first, raw))

    def test_half_turn_does_not_rebase_stream(self):
        self.assertEqual(unwrap([5, 32773, 6, 32774, 8]), [5, 6, 8])

    def test_late_packets_after_wrap(self):
        self.assertEqual(unwrap([65534, 0, 65535, 65534, 0, 1]),
                         [65534, 65536, 65537])

    def test_same_raw_number_reappears_in_next_epoch(self):
        self.assertEqual(unwrap([0, 22000, 44000, 0, 22000, 44000, 0]),
                         [0, 22000, 44000, 65536, 87536, 109536, 131072])

    def test_seeded_long_traces(self):
        # Start with known absolute sample numbers, then add noise and erase epochs.
        rng = random.Random(76041)
        for case in range(36):
            accepted = [rng.randrange(65536)]
            raw = accepted.copy()
            for _ in range(80):
                last = accepted[-1]
                for _ in range(rng.randrange(4)):
                    stale = rng.choice((last, last - 32768, last - rng.randint(1, 32767)))
                    raw.append(stale & 65535)
                accepted.append(last + rng.randint(1, 32767))
                raw.append(accepted[-1] & 65535)
            self.assertEqual(unwrap(raw), accepted, case)

    def test_container_type(self):
        for other in (None, 1, '123', (1, 2), {}, b''):
            with self.assertRaises(ValueError, msg=repr(other)):
                unwrap(other)

    def test_boolean_and_integer_subclass(self):
        class Reading(int):
            pass
        for bad in (True, False, Reading(2)):
            with self.assertRaises(ValueError, msg=repr(bad)):
                unwrap([1, bad])

    def test_reject_non_integer_including_first(self):
        for bad in ('4', 4.0, None, [], {}):
            with self.assertRaises(ValueError, msg=repr(bad)):
                unwrap([bad, 2])

    def test_bad_value_after_valid_prefix(self):
        for bad in (-1, 65536, 100000000):
            raw = [65000, 3, 1, bad]
            with self.assertRaises(ValueError, msg=repr(bad)):
                unwrap(raw)
            self.assertEqual(raw, [65000, 3, 1, bad])
