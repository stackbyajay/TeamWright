"""Cross-check plant schedules through independent accounting and regrouping."""
from itertools import combinations, product
import random
import unittest

from loadcurve import loadcurve


def expected(jobs):
    # Evaluate each elementary interval directly. Only used on small schedules.
    ticks = sorted({time for a, b, _ in jobs for time in (a, b)})
    result = []
    for a, b in zip(ticks, ticks[1:]):
        units = sum(w for left, right, w in jobs if left <= a < right)
        if not units:
            continue
        if result and result[-1][1:] == (a, units):
            a = result.pop()[0]
        result.append((a, b, units))
    return result


class PlantSchedules(unittest.TestCase):
    def check_schedule(self, jobs):
        original = jobs.copy()
        result = loadcurve(jobs)
        self.assertEqual(jobs, original)
        self.assertIs(type(result), list)
        self.assertEqual(result, expected(original))
        self.assertEqual(sum((b - a) * w for a, b, w in result),
                         sum((b - a) * w for a, b, w in original))
        return result

    def test_complete_two_job_catalogue(self):
        entries = [(a, b, w) for a, b in combinations(range(-2, 3), 2) for w in (1, 4)]
        for pair in product(entries, repeat=2):
            self.check_schedule(list(pair))

    def test_seeded_mixed_shift_logs(self):
        rng = random.Random(31401)
        for _ in range(64):
            jobs = []
            for _ in range(rng.randrange(1, 45)):
                start = rng.randrange(-40, 20)
                jobs.append((start, start + rng.randrange(1, 24), rng.randrange(1, 9)))
            self.check_schedule(jobs)
            self.check_schedule(jobs[::-1])

    def test_combine_workshop_summaries(self):
        workshops = [[(-5, 1, 2), (1, 8, 2)], [], [(2, 6, 7), (0, 3, 4)],
                     [(-5, -2, 1), (8, 12, 2), (0, 4, 3)]]
        raw = self.check_schedule([job for shop in workshops for job in shop])
        summaries = [self.check_schedule(shop) for shop in workshops]
        combined = self.check_schedule([span for group in summaries for span in group])
        self.assertEqual(combined, raw)
        self.assertEqual(self.check_schedule(combined), raw)

    def test_reassemble_daily_exports(self):
        jobs = [(-29, 5, 2), (-5, 12, 1), (12, 55, 1), (0, 48, 3), (49, 52, 2)]
        daily = []
        for day in range(-48, 72, 24):
            pieces = [(max(a, day), min(b, day + 24), w) for a, b, w in jobs
                      if a < day + 24 and day < b]
            daily.extend(self.check_schedule(pieces))
        self.assertEqual(self.check_schedule(daily), self.check_schedule(jobs))

    def test_meter_tariff_bands(self):
        jobs = [(1, 9, 1), (1, 4, 2), (3, 5, 7), (13, 19, 1), (17, 23, 4)]
        spans = self.check_schedule(jobs)
        bands = [(0, 4, 3), (4, 11, 2), (11, 18, 4), (18, 24, 3)]
        for lo, hi, price in bands:
            charge = sum(max(0, min(hi, b) - max(lo, a)) * w * price for a, b, w in spans)
            meter = sum(w * price for t in range(lo, hi) for a, b, w in jobs if a <= t < b)
            self.assertEqual(charge, meter)

    def test_deeply_nested_reservations(self):
        n = 8192
        jobs = [(-k, k, 3) for k in range(1, n + 1)]
        result = loadcurve(jobs)
        self.assertEqual(len(result), 2 * n - 1)
        self.assertEqual(result[n - 1], (-1, 1, 3 * n))
        for i in range(n - 1):
            self.assertEqual(result[i], (-n + i, -n + i + 1, 3 * (i + 1)))
            self.assertEqual(result[-1 - i], (n - i - 1, n - i, 3 * (i + 1)))
        self.assertEqual(jobs, [(-k, k, 3) for k in range(1, n + 1)])
