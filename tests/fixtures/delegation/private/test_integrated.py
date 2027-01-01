import unittest
from capture_frames import parse
from capture_grade import accepted
from capture_limits import limits
from capture_report import report
from pcm_clipping import clips
from sequence_gaps import missing


def check(text, max_clips, max_missing):
    frames = parse(text)
    peaks, gaps = clips(frames), missing(frames)
    return report(peaks, gaps, accepted(peaks, gaps, limits(max_clips, max_missing)))


class Capture(unittest.TestCase):
    def test_wrap_and_late_packet(self):
        text = '254,32767,-32768\n1,1,1\n0,-32768,-23\n3,0,0'
        self.assertEqual(check(text, 3, 3), dict(clipped_samples=3, missing_packets=3, passed=True))
        self.assertEqual(check(text, 3, 2), dict(clipped_samples=3, missing_packets=3, passed=False))

    def test_empty(self):
        self.assertEqual(check('\n', 0, 0), dict(clipped_samples=0, missing_packets=0, passed=True))

    def test_type(self):
        with self.assertRaises(ValueError):
            check('1,0,0', True, 3)
