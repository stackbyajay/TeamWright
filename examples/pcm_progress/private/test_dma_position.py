import unittest

from dma_position import absolute_frame


class PositionChecks(unittest.TestCase):
    def test_offsets_and_rollovers(self):
        for size in (1, 7, 192):
            for n in range(5 * size + 1):
                wraps, offset = divmod(n, size)
                actual = absolute_frame(wraps, offset, size)
                self.assertIs(type(actual), int)
                self.assertEqual(actual, n, (wraps, offset, size))

    def test_large_counter(self):
        self.assertEqual(absolute_frame(wraps=2**64 + 1, offset_frames=7, buffer_frames=8),
                         2**67 + 15)

    def test_invalid_snapshot(self):
        class Alias(int):
            pass

        for args in [(-1, 0, 8), (1, -1, 8), (0, 0, 0), (0, 0, -2), (3, 9, 8),
                     (True, 0, 8), (0, False, 8), (0, 0, True), (Alias(0), 0, 8),
                     ("0", 0, 8), (0, 0.0, 8), (0, 0, None)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                absolute_frame(*args)
