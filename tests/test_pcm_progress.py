"""Exercise the trace checker with a small frame-by-frame reference."""
import json
import random
from subprocess import run
import sys
from unittest import TestCase

from aura.engineering import ROOT
from examples.pcm_progress.check_progress import analyze


class PCMProgress(TestCase):
    root = ROOT/'examples/pcm_progress'

    def command(self, *args, text=None):
        return run([sys.executable, '-IBS', self.root/'check_progress.py', *args],
                   text=True, input=text, capture_output=True, timeout=10)

    def test_file_and_stdin(self):
        trace = self.root/'trace.json'
        result = self.command(trace)
        self.assertEqual(result.returncode, 0, result.stderr)
        pipe = self.command('-', text=trace.read_text())
        self.assertEqual((pipe.returncode, pipe.stdout), (0, result.stdout))
        data = json.loads(result.stdout)
        self.assertEqual((data['frames_advanced'], data['periods_crossed']), (481, 11))
        self.assertEqual([r['periods_crossed'] for r in data['intervals']], [1, 0, 1, 8, 1])

    def test_random_seeks_and_full_wraps(self):
        rng = random.Random(71)
        for period in (1, 7, 48, 64):
            for periods in (1, 3, 4):
                size = period * periods
                values = [rng.randrange(size)]
                for _ in range(30):
                    values.append(values[-1] + rng.choice([0, 1, 2*size, rng.randrange(3*size)]))
                points = [dict(wraps=x//size, offset_frames=x%size) for x in values]
                report = analyze(dict(buffer_frames=size, period_frames=period, snapshots=points))
                self.assertEqual(len(report['intervals']), len(points)-1)
                for row, a, b in zip(report['intervals'], values, values[1:]):
                    count = sum(i%period == 0 for i in range(a+1, b+1))
                    next_delta = next(d for d in range(1,period+1) if (b+d)%period == 0)
                    self.assertEqual((row['frames_advanced'], row['periods_crossed'],
                                      row['frames_until_next']), (b-a, count, next_delta))

    def test_invalid_trace_reports_no_partial_results(self):
        data = json.loads((self.root/'trace.json').read_text())
        for field, value in [('period_frames', 5), ('period_frames', True), ('buffer_frames', 0),
                             ('snapshots', []), ('snapshots', [{}]), ('extra', 1)]:
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                analyze(dict(data, **{field: value}))
        for last in [dict(wraps=0, offset_frames=0), dict(offset_frames=1),
                     dict(wraps=5, offset_frames=False), dict(wraps=5, offset_frames=192)]:
            data['snapshots'][-1] = last
            result = self.command('-', text=json.dumps(data))
            self.assertEqual((result.returncode, result.stdout), (2, ''))
        result = self.command('-', text='{"snapshots":[],"snapshots":[]}')
        self.assertIn('duplicate JSON key', result.stderr)
        self.assertEqual((result.returncode, result.stdout), (2, ''))
