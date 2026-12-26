import math
import random
import unittest

from capture_metrics import measure


class Levels(unittest.TestCase):
    def check(self, frames, channels, gaps):
        pcm = b''.join(x.to_bytes(3, 'little', signed=True) for frame in frames for x in frame)
        kept = [row for i, row in enumerate(frames) if not any(a <= i < b for a, b in gaps)]
        report = measure(pcm, channels, gaps)
        self.assertIs(type(report), dict)
        self.assertEqual(set(report), {'frames', 'valid_frames', 'channels'})
        for key, count in [('frames', len(frames)), ('valid_frames', len(kept))]:
            self.assertIs(type(report[key]), int)
            self.assertEqual(report[key], count)
        self.assertIs(type(report['channels']), list)
        self.assertEqual(len(report['channels']), channels)
        for i, stats in enumerate(report['channels']):
            self.assertEqual(set(stats), {'peak', 'rms', 'clipped'})
            values = [row[i] for row in kept]
            self.assertIs(type(stats['clipped']), int)
            self.assertEqual(stats['clipped'], sum(x in (-8388608, 8388607) for x in values))
            if values:
                self.assertIs(type(stats['peak']), int)
                self.assertEqual(stats['peak'], max(map(abs, values)))
                expected = math.sqrt(sum(x*x for x in values) / len(values))
                self.assertIs(type(stats['rms']), float)
                self.assertTrue(math.isclose(stats['rms'], expected, rel_tol=1e-12))
            else:
                self.assertIsNone(stats['rms'])
                self.assertIsNone(stats['peak'])

    def test_channel_order(self):
        self.check([(-8388608, 0, -1), (8388607, -1, -8388607),
                    (-8388608, 0, 123), (8388606, 0, 0)], 3, [])

    def test_losses_with_nonzero_bytes(self):
        self.check([(0, 0), (1, -3), (0, 0), (8388607, -8388608), (5, 9), (4, 8)],
                   2, [(0, 1), (3, 5)])

    def test_no_valid_frames(self):
        self.check([], 8, [])
        self.check([(1, -1)] * 4, 2, [(0, 4)])

    def test_real_silence(self):
        self.check([(0, 0)] * 5, 2, [(1, 4)])

    def test_seeded_levels(self):
        rng = random.Random(920)
        for channels in (1, 2, 5, 8):
            frames = [tuple(rng.randrange(-8388608, 8388608) for _ in range(channels))
                      for _ in range(5000)]
            self.check(frames, channels, [(0, 41), (230, 250), (4998, 5000)])

    def test_invalid_ranges(self):
        for ranges in [None, (), [1], [[1, 3]], [(1, 2, 3)], [(1, 1)], [(3, 2)],
                       [(3, 5)], [(-1, 0)], [(1, 2.0)], [(False, 1)], [(0, 1), (1, 2)],
                       [(2, 3), (0, 1)], [(0, 3), (2, 4)]]:
            with self.assertRaises(ValueError):
                measure(bytes(12), 1, ranges)

    def test_invalid_audio(self):
        for pcm, count in [(bytearray(6), 2), (bytes(3), True), (bytes(3), 0), (b'', 9),
                           (b'', 1.0), (b'', -1), (b'b', 1), (None, 1), ('abc', 1)]:
            with self.assertRaises(ValueError):
                measure(pcm, count, [])

    def test_oversize(self):
        with self.assertRaises(ValueError):
            measure(bytes(16777218), 1, [])
