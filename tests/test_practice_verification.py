"""Challenge each public practice verifier through the normal isolated path."""
from hashlib import sha256
from unittest import TestCase

from aura import oracles813, verify813
from tests.practice_controls import CONTROLS


class PracticeVerification(TestCase):
    def test_inputs_respect_contracts(self):
        valid = {
            'audio-02': lambda xs, cap: cap > 0,
            'audio-04': lambda xs: len(xs) % 2 == 0,
            'bitmasks-01': lambda v, i: 0 <= v < 256 and 0 <= i < 8,
            'bitmasks-02': lambda v, m: 0 <= v < 256 and 0 <= m < 256,
            'bitmasks-03': lambda v, w: 0 <= v < 256 and 1 <= w <= 8,
            'bitmasks-04': lambda v: 0 <= v < 256,
            'timing-01': lambda d, p: d >= 0 and p > 0,
            'timing-02': lambda xs: all(x >= 0 for x in xs),
            'timing-04': lambda h, m: 0 <= h < 24 and 0 <= m < 60,
            'boundaries-01': lambda n, x: n > 0 and x >= 0,
            'boundaries-04': lambda n, k: n >= 0 and k > 0,
        }
        for tag in ('state-02', 'state-03', 'state-04'):
            valid[tag] = lambda xs: set(xs) <= {0, 1, 2}
        for tag, allowed in valid.items():
            for args in oracles813._cases(tag):
                self.assertTrue(allowed(*args), (tag, args))

    def test_integer_tick_minimality(self):
        ticks = oracles813._EXPECT['timing-01']
        durations = set(range(1024))
        for bits in (16, 31, 32, 53, 63, 64, 127, 128, 255, 256):
            durations.update((2**bits - 1, 2**bits, 2**bits + 1))
        periods = [*range(1, 65), 65535, 2**53 + 1, 2**63, 2**128, 2**256 + 1]
        for duration in durations:
            for period in periods:
                count = ticks(duration, period)
                self.assertIs(type(count), int)
                self.assertTrue((count - 1) * period < duration <= count * period,
                                (duration, period, count))

    def test_elapsed_time_must_not_wrap(self):
        for modulus in (86400, 2**64):
            source = f"""def solve(durations):
    total = 0
    out = []
    for duration in durations:
        total = (total + duration) % {modulus}
        out.append(total)
    return out
"""
            with self.subTest(modulus=modulus):
                row = verify813.verify('timing-02', source, sha256(source.encode()).hexdigest())
                self.assertEqual(row['status'], 'FAIL')
                self.assertLess(row['controls_passed'], row['independent_controls'])

    def test_two_correct_and_one_faulty_per_assignment(self):
        self.assertEqual(CONTROLS.keys(), verify813._STARTERS.keys())
        for task, sources in CONTROLS.items():
            self.assertEqual(len(set(sources)), 3)
            for source, expected in zip(sources, ('PASS', 'PASS', 'FAIL'), strict=True):
                pin = sha256(source.encode()).hexdigest()
                with self.subTest(task=task, source=pin[:12]):
                    row = verify813.verify(task, source, pin)
                    self.assertEqual(row['status'], expected)
                    if expected == 'PASS':
                        self.assertEqual(row['candidate_passes'], row['total'])
                        self.assertEqual(row['controls_passed'], row['independent_controls'])
                        self.assertEqual(row['regressions'], 0)
                    else:
                        self.assertGreater(row['candidate_failures'], 0)
