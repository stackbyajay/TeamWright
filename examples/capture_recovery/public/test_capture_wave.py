import io
import unittest
import wave

from capture_wave import render


class WaveFile(unittest.TestCase):
    def test_stereo_frames(self):
        payload = bytes(range(24))
        with wave.open(io.BytesIO(render(payload, 2, 48000)), 'rb') as stream:
            self.assertEqual(stream.getparams()[:4], (2, 3, 48000, 4))
            self.assertEqual(stream.readframes(5), payload)

    def test_incomplete_frame(self):
        with self.assertRaises(ValueError):
            render(bytes(3), 2, 48000)
