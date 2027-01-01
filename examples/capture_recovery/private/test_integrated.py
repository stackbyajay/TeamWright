import io
import math
import unittest
import wave

from capture_restore import restore
from capture_metrics import measure
from capture_wave import render


class Capture(unittest.TestCase):
    def test_stereo_rollover(self):
        quiet = bytes(6)
        loud = b'\xff\xff\x7f\x00\x00\x80'
        arrivals = [(1, loud), (65535, quiet), (65535, quiet)]
        pcm, losses = restore(arrivals, start=65535, count=3, channels=2,
                              frames_per_packet=1, max_gap=2)
        self.assertEqual(losses, [(1, 2)])
        with wave.open(io.BytesIO(render(pcm, 2, 48000)), 'rb') as wav:
            self.assertEqual(wav.getparams()[:4], (2, 3, 48000, 3))
            audio = wav.readframes(3)
        self.assertEqual(audio, quiet + bytes(6) + loud)
        report = measure(audio, 2, losses)
        self.assertEqual(report['valid_frames'], 2)
        for stats, peak in zip(report['channels'], [8388607, 8388608], strict=True):
            self.assertEqual(stats['peak'], peak)
            self.assertEqual(stats['clipped'], 1)
            self.assertTrue(math.isclose(stats['rms'], peak / math.sqrt(2), rel_tol=1e-12))

    def test_two_seconds_four_channels(self):
        # A clean reference with a 1 ms packet period. Remove three losses
        # before delivery and verify exactly which frames were concealed.
        frame = bytes.fromhex('010000 feffff 000000 000080')
        packet = frame * 48
        dropped = {3, 4, 1999}
        stream = [((65000+i) % 65536, packet) for i in reversed(range(2000))
                  if i not in dropped]
        pcm, losses = restore(stream, start=65000, count=2000, channels=4,
                              frames_per_packet=48, max_gap=2)
        self.assertEqual(losses, [(144, 240), (95952, 96000)])
        with wave.open(io.BytesIO(render(pcm, 4, 48000)), 'rb') as wav:
            self.assertEqual(wav.getnframes(), 96000)
            decoded = wav.readframes(96000)
        self.assertEqual(decoded, b''.join(bytes(len(packet)) if i in dropped else packet
                                          for i in range(2000)))
        valid = 1997 * 48
        self.assertEqual(measure(decoded, 4, losses),
                         dict(frames=96000, valid_frames=valid, channels=[
                             dict(peak=1, rms=1.0, clipped=0),
                             dict(peak=2, rms=2.0, clipped=0),
                             dict(peak=0, rms=0.0, clipped=0),
                             dict(peak=8388608, rms=8388608.0, clipped=valid)]))

    def test_whole_window_erased(self):
        pcm, losses = restore([], start=0, count=3, channels=1, frames_per_packet=5,
                              max_gap=3)
        report = measure(pcm, 1, losses)
        self.assertEqual(report, dict(frames=15, valid_frames=0,
                                      channels=[dict(peak=None, rms=None, clipped=0)]))
        with wave.open(io.BytesIO(render(pcm, 1, 44100)), 'rb') as wav:
            self.assertEqual(wav.readframes(16), bytes(45))
