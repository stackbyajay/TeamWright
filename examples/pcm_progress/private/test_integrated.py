import unittest

from dma_position import absolute_frame
from pcm_periods import period_progress


class CaptureProgress(unittest.TestCase):
    def test_sparse_trace(self):
        snapshots = [(0, 191), (1, 0), (1, 0), (1, 49), (3, 49), (3, 96)]
        positions = [absolute_frame(w, offset, 192) for w, offset in snapshots]
        intervals = [period_progress(a, b, 48) for a, b in zip(positions, positions[1:])]
        self.assertEqual(intervals, [(1, 48), (0, 48), (1, 47), (8, 47), (1, 48)])
        self.assertEqual(period_progress(positions[0], positions[-1], 48), (11, 48))

    def test_restart_requires_a_new_trace(self):
        with self.assertRaises(ValueError):
            period_progress(absolute_frame(3, 2, 128), absolute_frame(0, 120, 128), 32)
