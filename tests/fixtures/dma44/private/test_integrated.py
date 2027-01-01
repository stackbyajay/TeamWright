"""End-to-end ring and byte-stream invariants, independent of a reference planner."""
import random
import unittest

from dma_plan import plan


class RingConsumer(unittest.TestCase):
    def test_chained_batches(self):
        ring = [None] * 4
        head = 3
        completions = []
        for batch in ([(4094, 3)], [], [(92, 2), (94, 3), (8, 1)]):
            entries, head = plan(batch, 4, len(ring), head)
            for slot, address, length, last in entries:
                ring[slot] = (address, length)
                if last:
                    completions.append(slot)
        self.assertEqual(completions, [0, 3])
        self.assertEqual(head, 0)
        self.assertEqual(ring, [(4096, 1), (92, 4), (96, 1), (8, 1)])

    def test_rejected_batch_does_not_advance_the_consumer(self):
        prior, head = plan([(5, 2)], 6, 2, 0)
        with self.assertRaises(OverflowError):
            plan([(4095, 12)], 6, 2, head)
        self.assertEqual(plan([(4095, 7)], 6, 2, head),
                         ([(1, 4095, 1, False), (0, 4096, 6, True)], 1))
        self.assertEqual(prior, [(0, 5, 2, True)])

    def test_segmentation_invariance(self):
        whole = [(4090, 4130), (2048, 6)]
        fragments = [(4090, 10), (4100, 4000), (100, 0), (8100, 120),
                     (2048, 2), (2050, 4)]
        self.assertEqual(plan(whole, 257, 22, 14), plan(fragments, 257, 22, 14))

    def test_byte_oracle_and_maximal_packing(self):
        # Expand the ordered input to single-byte addresses. No conversion algorithm
        # is shared with the planner. A cut must be forced by a page, gap or limit.
        rng = random.Random(741029)
        for case in range(48):
            limit = rng.choice((1, 3, 7, 12, 8192))
            address = 4096 * rng.randrange(1, 5) - rng.randrange(1, 10)
            spans = []
            for _ in range(8):
                length = rng.randrange(0, 12)
                spans.append((address, length))
                address += length + rng.choice((0, 0, 0, -3, 2, 49))
            expected = [byte for start, size in spans for byte in range(start, start + size)]
            slots = len(expected) + 1
            head = slots - 1
            with self.subTest(case=case):
                entries, following = plan(spans, limit, slots, head)
                self.assertEqual(following, (head + len(entries)) % slots)
                observed = []
                for i, (slot, start, length, last) in enumerate(entries):
                    self.assertEqual(slot, (head + i) % slots)
                    self.assertIs(last, i == len(entries) - 1)
                    self.assertTrue(0 < length <= limit)
                    end = start + length
                    self.assertEqual(start // 4096, (end - 1) // 4096)
                    if not last and length < limit and end % 4096:
                        self.assertNotEqual(end, entries[i + 1][1])
                    self.assertLessEqual(len(observed) + length, len(expected))
                    observed.extend(range(start, end))
                self.assertEqual(observed, expected)
