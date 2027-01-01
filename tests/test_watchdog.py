"""Deterministic policy checks. No sleeping or provider requests."""
from time import monotonic
from unittest import TestCase

from aura.watchdog import Limits, TIMEOUTS, due, tripped


class Watchdog(TestCase):
    def test_limits(self):
        self.assertEqual(Limits(), Limits(15, 45, 90, 30, 300, 420, 2))
        for field in ('heartbeat', 'stale', 'startup', 'silence', 'first_answer', 'total'):
            for bad in (0, -1, True, None, '1', float('nan'), float('inf'), 10**500):
                with self.subTest(field=field, bad=bad), self.assertRaisesRegex(ValueError, field):
                    Limits(**{field: bad})
        for bad in (0, -1, False, True, 1.0, 1.5, '2', None):
            with self.subTest(strikes=bad), self.assertRaisesRegex(ValueError, 'strikes'):
                Limits(strikes=bad)

    def test_absolute_startup_and_heartbeat(self):
        start = monotonic()
        state = dict(start=start, last_frame=None, first_answer=None)
        self.assertEqual(due(Limits(), heartbeat=start, **state), (start + 45, 'HEARTBEAT_MISSING'))
        self.assertEqual(due(Limits(), heartbeat=start + 75, **state), (start + 90, 'STARTUP_TIMEOUT'))

    def test_silence_replaces_startup_and_only_frames_renew_it(self):
        state = dict(start=10, first_answer=None, last_frame=99)
        for beat in (85, 115):
            self.assertEqual(due(Limits(), heartbeat=beat, **state), (129, 'STREAM_STALLED'))
        state['last_frame'] = 120
        self.assertEqual(due(Limits(), heartbeat=115, **state), (150, 'STREAM_STALLED'))

    def test_activity_cannot_renew_absolute_caps(self):
        for elapsed in (275, 299):
            self.assertEqual(due(Limits(), start=10, heartbeat=10 + elapsed, last_frame=10 + elapsed,
                                 first_answer=None), (310, 'NO_ANSWER_TEXT'))
        for elapsed in (395, 419):
            self.assertEqual(due(Limits(), start=10, heartbeat=10 + elapsed, last_frame=10 + elapsed,
                                 first_answer=309), (430, 'TOTAL_DEADLINE'))

    def test_fractional_boundary_and_late_answer(self):
        limits = Limits(.125, .5, .625, .25, .75, 1.25)
        state = dict(start=0, heartbeat=.625, last_frame=.875)
        for first in (.75, .875):
            self.assertEqual(due(limits, first_answer=first, **state), (.75, 'NO_ANSWER_TEXT'))
        self.assertEqual(due(limits, first_answer=.625, **state), (1.125, 'STREAM_STALLED'))
        self.assertEqual(due(limits, start=0, heartbeat=0, last_frame=0, first_answer=0),
                         (.25, 'STREAM_STALLED'))

    def test_ties_follow_fixed_priority(self):
        state = dict(start=4, heartbeat=4, last_frame=None, first_answer=None)
        for total, answer, expected in ((45, 45, 'TOTAL_DEADLINE'), (90, 45, 'NO_ANSWER_TEXT'),
                                        (90, 60, 'STARTUP_TIMEOUT')):
            limits = Limits(total=total, first_answer=answer, startup=45)
            self.assertEqual(due(limits, **state), (49, expected))

    def test_bad_timestamps(self):
        state = dict(start=4, heartbeat=5, last_frame=6, first_answer=5)
        for field, bad in (('start', -1), ('heartbeat', 3), ('last_frame', 3), ('first_answer', 7),
                           ('last_frame', None), *((k, float('nan')) for k in state)):
            with self.subTest(field=field, bad=bad), self.assertRaises(ValueError):
                due(Limits(), **(state | {field: bad}))

    def test_only_consecutive_terminal_timeouts_trip(self):
        self.assertEqual(TIMEOUTS, {'HEARTBEAT_MISSING', 'STARTUP_TIMEOUT', 'STREAM_STALLED',
                                    'NO_ANSWER_TEXT', 'TOTAL_DEADLINE'})
        self.assertFalse(tripped(Limits(), []))
        for reason in TIMEOUTS:
            self.assertFalse(tripped(Limits(), [reason]))
            self.assertTrue(tripped(Limits(), ['COMPLETED', reason, 'STARTUP_TIMEOUT']))
            for reset in ('COMPLETED', 'INTERRUPTED', 'INVALID_RESPONSE'):
                self.assertFalse(tripped(Limits(), [reason, reason, reset]))
                self.assertFalse(tripped(Limits(), [reason, reset, reason]))
            self.assertTrue(tripped(Limits(strikes=1), [reason]))
            self.assertFalse(tripped(Limits(strikes=3), [reason] * 2))
            self.assertTrue(tripped(Limits(strikes=3), [reason] * 3))
