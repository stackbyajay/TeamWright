"""Generate absolute traces, then expose only low bytes to the decoder."""
import random
import unittest

from pulses import windows


def channels(trace, stop):
    # Work with known absolute times. Collect level changes for each channel
    # independently and pair alternating transition times, including a final low.
    expected = []
    for channel in range(4):
        observations = [(time, level) for time, ch, level in trace if ch == channel]
        observations.append((stop, 0))
        prior = [0] + [level for _, level in observations[:-1]]
        changes = [time for prev, (time, level) in zip(prior, observations) if prev != level]
        expected.extend((a, b, channel) for a, b in zip(changes[::2], changes[1::2]) if a < b)
    return sorted(expected)


class Capture(unittest.TestCase):
    def test_encoder_decoder_round_trip(self):
        rng = random.Random(45267)
        for case in range(48):
            time = rng.randrange(256)
            trace = []
            for _ in range(8 + case):
                trace.append((time, rng.randrange(4), rng.randrange(2)))
                time += rng.choice((0, 0, 1, 127, rng.randrange(128)))
            expected = channels(trace, time)
            wire = [(t & 255, c, v) for t, c, v in trace]
            with self.subTest(case=case):
                self.assertEqual(windows(wire, time & 255), expected)

    def test_many_rollovers_without_transitions(self):
        trace = [((i * 100) & 255, i % 4, 1) for i in range(800)]
        self.assertEqual(windows(trace, 80000 & 255), [(100 * i, 80000, i) for i in range(4)])

    def test_capture_reset_after_bad_stop(self):
        inputs = [(251, 3, 1), (253, 2, 1)]
        with self.assertRaises(ValueError):
            windows(inputs.copy(), 125)
        self.assertEqual(windows([(0, 3, 0)], 1), [])
        self.assertEqual(windows(inputs.copy(), 0), [(251, 256, 3), (253, 256, 2)])

    def test_replay_without_shared_state(self):
        capture = [(12, 0, 1), (105, 0, 1), (205, 1, 0), (9, 2, 1)]
        snapshot = windows(capture, 10)
        self.assertEqual(windows(capture, 17), [(12, 273, 0), (265, 273, 2)])
        self.assertEqual(snapshot, [(12, 266, 0), (265, 266, 2)])
