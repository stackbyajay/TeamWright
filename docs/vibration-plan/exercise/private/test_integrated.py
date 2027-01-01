import unittest
from adc_decode import decode
from alarm_limits import limits
from sample_changes import changes
from shock_report import runs


def monitor(payload, threshold, minimum):
    return runs(changes(decode(payload)), limits(threshold, minimum))


def wire(samples):
    return b''.join((n % 4096).to_bytes(2, 'little') for n in samples)


class Pipeline(unittest.TestCase):
    def test_extreme_jumps(self):
        self.assertEqual(monitor(wire([-2048, 2047, -2048, 2047]), 4095, 3), [(1, 3, 1)])
        self.assertEqual(monitor(wire([-2048, 2047, -2048, 2047]), 4095, 4), [])

    def test_independent_bursts(self):
        data = [0, -8, 4, -8, -7, 5, 5, 9, 17, -1, 9]
        self.assertEqual(monitor(wire(data), 8, 2), [(1, 3, 2), (8, 10, 9)])

    def test_short_captures(self):
        for data in ([], [-1], [7, -7], [1, 1, 1]):
            with self.subTest(n=len(data)):
                self.assertEqual(monitor(wire(data), 1, 2), [])

    def test_settings_rejected_on_empty_capture(self):
        for threshold, minimum in ((0, 1), (1, False), (True, 1), (1, -1)):
            with self.subTest(threshold=threshold, minimum=minimum), self.assertRaises(ValueError):
                monitor(b'', threshold, minimum)

    def test_bad_frame_after_valid_shock(self):
        for tail in (b'x', bytes.fromhex('ff1f')):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                monitor(wire([0, 1, 0]) + tail, 1, 2)
