import unittest

from pcm_size import payload_bytes
from periods import elapsed_periods


class AudioTransferScenario(unittest.TestCase):
    def test_stream_with_uneven_observations(self):
        # 205 frames total; two full 96-frame periods and 13 residual frames.
        for fmt, expected_bytes, period_bytes in [
            ("S24_LE", 1640, 768), ("S24_3LE", 1230, 576)
        ]:
            with self.subTest(fmt=fmt):
                position = transferred = callbacks = 0
                for chunk in (95, 0, 3, 107):
                    transferred += payload_bytes(chunk, 2, fmt)
                    callbacks += elapsed_periods(position, position + chunk, 96)
                    position += chunk
                self.assertEqual(callbacks, 2)
                self.assertEqual(transferred, expected_bytes)
                self.assertEqual(transferred - callbacks * period_bytes,
                                 payload_bytes(13, 2, fmt))


if __name__ == "__main__":
    unittest.main()
