"""Timing histories and forecasts for plain, verified local missions."""
import unittest
from unittest.mock import patch

from aura import design, dialogue, manager, pace
from tests import test_supervision47 as fixtures


def observation(mode='MANUAL'):
    events = [dict(action=action, task=name, at=at) for action, name, at in (
        ('SUBMIT', 'a', 16), ('SUBMIT', 'b', 16),
        ('CHECK', 'a', 18), ('CHECKED', 'a', 22),
        ('CHECK', 'b', 23), ('CHECKED', 'b', 28), ('JOINED', None, 32))]
    state = dict(id='run', plan_id='plan', events=events,
                 plan=dict(scope=dict(recommendation=dict(compute={}))),
                 tasks={name: dict(attempt=1) for name in 'ab'})
    task = dict(stage='VERIFIED', mode=mode, provider_seconds=None,
                estimate_minutes=[8, 16], dispatch_wait_seconds=0)
    clock = dict(mission='run', plan_id='plan', mode=mode, integration='PASS',
                 overall=dict(stage='READY_FOR_REVIEW', outcome='EARLY', actual_seconds=32),
                 tasks=dict(a=dict(task, actual_seconds=14, pickup_wait_seconds=2,
                                   review_wait_seconds=2, review_seconds=4),
                            b=dict(task, actual_seconds=16, pickup_wait_seconds=None,
                                   review_wait_seconds=7, review_seconds=5)))
    return state, clock


def draft(cap=2):
    return dict(recommendation=dict(selected=dict(cap=cap, low=24, high=48)),
                mission=dict(tasks=[dict(id=name, needs=[]) for name in 'ab']),
                scope=dict(work_minutes={name: [8, 16] for name in 'ab'}))


class Pace(unittest.TestCase):
    def assert_invalid(self, state, clock, mode='MANUAL'):
        with patch.object(pace, 'observe', return_value=(state, clock)), self.assertRaises(ValueError):
            pace.sample('run', mode)

    def test_simultaneous_submissions_count_reviewer_contention_once(self):
        with patch.object(pace, 'observe', return_value=observation()):
            profile = pace.fit(['run'], 'MANUAL')
        a, b = profile['observations'][0]['tasks']
        self.assertEqual([a['build_seconds'], b['build_seconds']], [16, 16])
        # The second review includes just one second of idle wait after a finished.
        self.assertEqual([a['review_seconds'], b['review_seconds']], [6, 6])
        self.assertEqual(profile['basis'], 'LIMITED')
        self.assertEqual(profile['seconds_per_weight'], [1, 2, 3])
        result = pace.forecast(draft(), profile)
        self.assertEqual((result['low'], result['typical'], result['high']), (16, 32, 48))
        self.assertEqual(pace.forecast(draft(cap=1), profile)['typical'], 48)

    def test_bad_clocks_and_unresolved_intervals(self):
        invalid = (True, -1, '2', float('nan'), float('inf'), 10**13, 10**400)
        for field in ('actual_seconds', 'pickup_wait_seconds', 'review_wait_seconds', 'review_seconds'):
            for value in invalid:
                state, clock = observation()
                clock['tasks']['a'][field] = value
                with self.subTest(field=field, value=value):
                    self.assert_invalid(state, clock)
        for value in (*invalid, None):
            state, clock = observation()
            clock['overall']['actual_seconds'] = value
            with self.subTest(overall=value):
                self.assert_invalid(state, clock)
        for field in ('actual_seconds', 'review_wait_seconds', 'review_seconds'):
            state, clock = observation()
            clock['tasks']['b'][field] = None
            with self.subTest(field=field):
                self.assert_invalid(state, clock)
        state, clock = observation()
        state['events'][-1]['at'] = 28
        self.assert_invalid(state, clock)

    def test_keep_provider_fixture_and_manual_history_separate(self):
        for mode, requested, changes in (
                ('MANUAL', 'FIXTURE', {}), ('FIXTURE', 'MANUAL', {}),
                ('PROVIDER', 'PROVIDER', {}), ('MANUAL', 'MANUAL', dict(mode='PROVIDER')),
                ('MANUAL', 'MANUAL', dict(provider_seconds=0)),
                ('FIXTURE', 'FIXTURE', dict(provider_seconds=2))):
            state, clock = observation(mode)
            clock['tasks']['a'].update(changes)
            with self.subTest(mode=mode, requested=requested, changes=changes):
                self.assert_invalid(state, clock, requested)

    def test_snapshot_change_rejected(self):
        state, clock = observation()
        changed = dict(state, events=state['events'][:-1])
        with patch.object(pace, '_snapshot', side_effect=[state, changed]), patch.object(
                pace, 'report', return_value=clock), self.assertRaises(ValueError):
            pace.observe('run')

    def test_duplicate_mission_or_copied_events_rejected(self):
        with patch.object(pace, 'observe', return_value=observation()):
            row = pace.sample('run', 'MANUAL')
        for field in ('mission', 'events'):
            other = dict(row, **{field: 'different'})
            with self.subTest(field=field), patch.object(
                    pace, 'sample', side_effect=[row, other]), self.assertRaisesRegex(ValueError, 'duplicate'):
                pace.fit(['first', 'second'], 'MANUAL')

    def test_history_limits_order_and_mission_weighting(self):
        for count in (0, 33):
            with self.subTest(count=count), self.assertRaises(ValueError):
                pace.fit(range(count), 'MANUAL')

        def sample(n, mode):
            task = dict(weight=8, build_seconds=8*n, review_seconds=2)
            return dict(mission=str(n), events=str(n), mode=mode, integration_seconds=4,
                        tasks=[task] * (8 if n == 4 else 1))

        with patch.object(pace, 'sample', side_effect=sample):
            profile = pace.fit([1, 2, 4], 'MANUAL')
            self.assertEqual(profile, pace.fit([4, 1, 2], 'MANUAL'))
        self.assertEqual(profile['basis'], 'HISTORICAL')
        self.assertEqual(profile['seconds_per_weight'], [0.75, 2, 5])

    def test_no_history_preserves_the_design_range_in_seconds(self):
        self.assertEqual(pace.forecast(draft(), None),
                         dict(basis='UNMEASURED', low=1440, high=2880, typical=None, unit='seconds'))

    def test_completed_local_fixture_is_read_only(self):
        team = fixtures.Supervision()
        self.addCleanup(team.doCleanups)
        team.start()
        with self.assertRaises(ValueError):
            pace.fit([team.root], 'FIXTURE')
        team.verify('a')
        team.verify('b')
        manager.dispatch(team.root)
        team.verify('c')
        team.q.join('quality')
        before = team.q.snapshot()
        profile = pace.fit([team.root], 'FIXTURE')
        self.assertEqual(profile['observations'][0]['mission'], before['id'])
        plan = design.design(dialogue.read(team.project / 'design.json'))
        result = pace.forecast(plan, profile)
        self.assertEqual(set(result['build_seconds']), {'a', 'b', 'c'})
        self.assertGreaterEqual(result['low'], 6)  # Two builds, three reviews, one integration.
        self.assertLessEqual(result['low'], result['typical'])
        self.assertLessEqual(result['typical'], result['high'])
        self.assertEqual(before, team.q.snapshot())
