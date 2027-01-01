import unittest
from adc_decode import decode


class BytesSubclass(bytes):
    pass


class DecodeChecks(unittest.TestCase):
    def test_full_domain_and_wire_order(self):
        raw = b''.join(n.to_bytes(2, 'little') for n in range(4096))
        expected = list(range(2048)) + list(range(-2048, 0))
        decoded = decode(raw)
        self.assertEqual(decoded, expected)
        self.assertTrue(all(type(value) is int for value in decoded))

    def test_empty_and_repetition(self):
        self.assertEqual(decode(b''), [])
        self.assertEqual(decode(bytes.fromhex('0008 ff07 0008 0008 0000')), [-2048, 2047, -2048, -2048, 0])

    def test_padding_anywhere(self):
        for pad in range(1, 16):
            with self.subTest(pad=pad), self.assertRaises(ValueError):
                decode(bytes([7, 0, 255, (pad << 4) | 15, 8, 0]))

    def test_even_bytes_then_trailing_byte(self):
        with self.assertRaises(ValueError):
            decode(bytes.fromhex('0200 0300 00'))

    def test_bytes_only(self):
        for i, value in enumerate([None, 0, '', bytearray(2), memoryview(b''), BytesSubclass(2), [0, 0]]):
            with self.subTest(i=i), self.assertRaises(ValueError):
                decode(value)
