import unittest

from pcm_size import payload_bytes


class TransferExamples(unittest.TestCase):
    def test_stereo_s16(self):
        self.assertEqual(payload_bytes(48, 2, "S16_LE"), 192)

    def test_packed_and_padded(self):
        self.assertEqual(payload_bytes(8, 2, "S24_3LE"), 48)
        self.assertEqual(payload_bytes(8, 2, "S24_LE"), 64)

    def test_invalid_channels(self):
        with self.assertRaises(ValueError):
            payload_bytes(48, 0, "S16_LE")


if __name__ == "__main__":
    unittest.main()
