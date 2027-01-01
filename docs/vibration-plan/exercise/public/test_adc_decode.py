import unittest
from adc_decode import decode


class Capture(unittest.TestCase):
    def test_signed_words(self):
        self.assertEqual(decode(bytes.fromhex('2301 fe0f')), [291, -2])

    def test_truncated(self):
        with self.assertRaises(ValueError):
            decode(b'x')
