import io
import struct
import unittest
import wave

from capture_wave import render


class Header(unittest.TestCase):
    def check(self, pcm, channels, rate):
        data = render(pcm, channels, rate)
        self.assertIs(type(data), bytes)
        header = struct.unpack_from('<4sI4s4sIHHIIHH4sI', data)
        self.assertEqual(header, (b'RIFF', len(data) - 8, b'WAVE', b'fmt ', 16, 1,
                                  channels, rate, rate*channels*3, channels*3, 24,
                                  b'data', len(pcm)))
        self.assertEqual(data[44:44 + len(pcm)], pcm)
        self.assertIn(data[44 + len(pcm):], (b'', b'\x00') if len(pcm)%2 else (b'',))
        with wave.open(io.BytesIO(data), 'rb') as source:
            self.assertEqual(source.getnframes(), len(pcm)//(3*channels))
            self.assertEqual(source.readframes(source.getnframes()+1), pcm)

    def test_odd_bytes_and_extreme_rates(self):
        self.check(b'\x01\x00\x80', 1, 1)
        self.check(bytes(range(45)), 5, 384000)

    def test_empty(self):
        self.check(b'', 8, 8000)

    def test_many_channels(self):
        self.check(bytes(range(240)) * 101, 8, 192000)

    def test_invalid_audio(self):
        for pcm in [bytes(8), b'abc', None, 'abcdef', bytearray(6), bytes(16777218)]:
            with self.assertRaises(ValueError):
                render(pcm, 2, 96000)

    def test_invalid_parameters(self):
        for ch, rate in [(9, 48000), (True, 1), (1, True), (0, 8000),
                         (1, 0), (1, 384001), (1, 2.0), (1.0, 44100)]:
            with self.assertRaises(ValueError):
                render(b'', ch, rate)
