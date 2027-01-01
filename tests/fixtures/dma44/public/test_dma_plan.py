import unittest
from dma_plan import plan


class Example(unittest.TestCase):
    def test_transfer(self):
        self.assertEqual(plan([(12, 6)], 4, 4, 1),
                         ([(1, 12, 4, False), (2, 16, 2, True)], 3))

    def test_empty(self):
        self.assertEqual(plan([], 7, 3, 1), ([], 1))
