"""Validate the complete repair against sample numbers known before wrapping."""
import random
import unittest

from sensor_counter import unwrap
from missing_ranges import gaps


class Joined(unittest.TestCase):
    def test_capture_with_no_arrivals(self):
        self.assertEqual(gaps(unwrap([]), 65490, 65580), [(65490, 65580)])

    def test_complete_traffic_with_late_packets(self):
        raw = [65534, 65535, 0, 65535, 1, 1, 2]
        observed = unwrap(raw)
        self.assertEqual(observed, list(range(65534, 65539)))
        self.assertEqual(gaps(observed, 65534, 65539), [])

    def test_gap_across_wrap_and_at_both_edges(self):
        raw = [65533, 65533, 2, 1, 5]
        self.assertEqual(gaps(unwrap(raw), 65532, 65543),
                         [(65532, 65533), (65534, 65538), (65539, 65541), (65542, 65543)])

    def test_ambiguous_reading_does_not_extend_window(self):
        self.assertEqual(gaps(unwrap([100, 32868, 100, 102]), 100, 103),
                         [(101, 102)])

    def test_seeded_packet_losses(self):
        rng = random.Random(87665)
        for trial in range(32):
            start, stop = 65504, 65600
            observed = [start]
            missing = []
            # Generate loss runs separated by observed packets before wrapping.
            cursor = start + 1
            while cursor < stop:
                end = min(stop, cursor + rng.randrange(1, 8))
                missing.append((cursor, end))
                cursor = min(stop, end + rng.randrange(1, 5))
                observed.extend(range(end, cursor))
            raw = []
            for tick in observed:
                raw.extend((tick % 65536, tick % 65536, (tick - 1) % 65536))
            extended = unwrap(raw)
            self.assertEqual(extended, observed, trial)
            self.assertEqual(gaps(extended, start, stop), missing, trial)
