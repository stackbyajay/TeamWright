import random
import unittest

from capture_restore import restore


class Timeline(unittest.TestCase):
    def run_case(self, arrivals, **options):
        config = dict(start=0, count=1, channels=1, frames_per_packet=1, max_gap=0)
        return restore(arrivals, **(config | options))

    def test_edges_and_separate_runs(self):
        actual = self.run_case([(1, b'abcdef'), (4, bytes(6))], count=7,
                               frames_per_packet=2, max_gap=2)
        self.assertEqual(actual, (bytes(6) + b'abcdef' + bytes(30),
                                  [(0, 2), (4, 8), (10, 14)]))

    def test_losses_exceed_limit(self):
        with self.assertRaises(ValueError):
            self.run_case([], count=3, max_gap=2)
        for slots in [(0, 4), (3, 4), (0, 1)]:
            with self.assertRaises(ValueError):
                self.run_case([(s, b'abc') for s in slots], count=5, max_gap=2)

    def test_window_rejection(self):
        for seq in [65533, 2, 65536, -1, 32766, True, 0.0]:
            with self.assertRaises(ValueError):
                self.run_case([(seq, b'abc')], start=65534, count=4, max_gap=4)

    def test_repeated_arrivals(self):
        arrivals = [[0, b'abc']] * 30 + [(1, b'xyz'), (0, b'abc')]
        self.assertEqual(self.run_case(iter(arrivals), count=2), (b'abcxyz', []))
        self.assertEqual(len(arrivals), 32)
        with self.assertRaises(ValueError):
            self.run_case([*arrivals, (1, b'xyZ')], count=2)

    def test_packet_shape(self):
        for packets in [[(0, b'ab')], [(0, b'abcd')], [(0, 'abc')],
                        [(0, bytearray(b'abc'))], [(0, None)], [(0,)], [None], None,
                        [(0, b'abc', None)], [dict.fromkeys([0, b'abc'])]]:
            with self.assertRaises(ValueError):
                self.run_case(packets)

    def test_settings(self):
        for field, values in dict(start=[False, -1, 65536], count=[True, 0, 32769],
                                  channels=[True, 0, 9], frames_per_packet=[0, 4097, 1.0],
                                  max_gap=[-1, 32769, False]).items():
            for value in values:
                with self.assertRaises(ValueError):
                    self.run_case([(0, b'abc')], **{field: value})

    def test_reject_big_window(self):
        with self.assertRaises(ValueError):
            self.run_case([], count=171, channels=8, frames_per_packet=4096, max_gap=171)

    def test_long_window_at_rollover(self):
        packets = [(32766, b'end'), (65535, b'abc'), (0, b'xyz')]
        pcm, ranges = self.run_case(packets, start=65535, count=32768, max_gap=32768)
        self.assertIs(type(pcm), bytes)
        self.assertEqual(pcm, b'abcxyz' + bytes(32765*3) + b'end')
        self.assertEqual(ranges, [(2, 32767)])

    def test_seeded_shuffles(self):
        # Derive the expected output in the original order, before any transport effects.
        rng = random.Random(1931)
        for _ in range(48):
            size, channels, frames = rng.randint(12, 93), rng.randint(1, 8), rng.randint(1, 31)
            start = 65536 - rng.randrange(1, size)
            loss = [rng.random() < .18 for i in range(size)]
            chunks = [rng.randbytes(3*channels*frames) for i in range(size)]
            arrived = [((start + i) % 65536, chunk) for i, chunk in enumerate(chunks)
                       if not loss[i]]
            rng.shuffle(arrived)
            arrived.extend(arrived[::7])
            data = b''.join(bytes(len(chunk)) if loss[i] else chunk
                            for i, chunk in enumerate(chunks))
            changes = [i*frames for i, (a, b) in enumerate(zip([False] + loss, loss + [False]))
                       if a != b]
            ranges = list(zip(changes[::2], changes[1::2]))
            self.assertEqual(self.run_case(iter(arrived), start=start, count=size,
                                           channels=channels, frames_per_packet=frames,
                                           max_gap=size), (data, ranges))
