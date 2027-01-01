import unittest

from pcm_size import payload_bytes


class TransferChecks(unittest.TestCase):
    def test_all_sample_containers(self):
        # Physical sizes for 119 frames, 7 channels. Precision can differ from width.
        for fmt, expected in [
            ("S16_LE", 1666), ("S24_3LE", 2499),
            ("S24_LE", 3332), ("S32_LE", 3332),
        ]:
            with self.subTest(fmt=fmt):
                observed = payload_bytes(frames=119, channels=7, sample_format=fmt)
                self.assertIs(type(observed), int)
                self.assertEqual(observed, expected)

    def test_no_data(self):
        result = payload_bytes(0, 1, "S32_LE")
        self.assertIs(type(result), int)
        self.assertEqual(result, 0)

    def test_exact_large_counts(self):
        self.assertEqual(payload_bytes(2**65 + 1, 1, "S24_3LE"), 3 * 2**65 + 3)

    def test_bad_counts(self):
        for frames, channels in [
            (True, 1), (False, 1), (1, True), (-1, 2), (1, -2),
            (0, 0), (0, 1.0), (2.0, 2), ("2", 2), (1, None),
        ]:
            with self.subTest(frames=frames, channels=channels):
                with self.assertRaises(ValueError):
                    payload_bytes(frames, channels, "S16_LE")

    def test_bad_formats_even_if_empty(self):
        class Alias(str):
            pass

        for fmt in ["S20_3LE", "s16_le", "S16_LE ", Alias("S16_LE"), None, []]:
            with self.subTest(fmt=fmt):
                with self.assertRaises(ValueError):
                    payload_bytes(0, 2, fmt)


if __name__ == "__main__":
    unittest.main()
