import unittest
from sensor_counter import unwrap


class CounterExamples(unittest.TestCase):
    def test_rollover(self):
        self.assertEqual(unwrap([65534, 65535, 0, 3]), [65534, 65535, 65536, 65539])

    def test_duplicate_and_late(self):
        self.assertEqual(unwrap([7, 7, 9, 6, 11]), [7, 9, 11])

    def test_empty(self):
        self.assertEqual(unwrap([]), [])

    def test_reject_bool(self):
        with self.assertRaises(ValueError):
            unwrap([4, True])
