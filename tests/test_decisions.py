"""Exercise advisory staffing, replays and follow-up without dispatch."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from aura.__main__ import main
from aura import decisions, dialogue, pace
from aura.design import preview
from aura.engineering import digest
from aura.queue import Queue

BRIEF = """Goal: Measure stereo channels.
Outcome: Return both peaks.
Constraint: Use exact arithmetic.
Inputs: raw
Deliver: left, right
Produce left from raw | Reject invalid left frames. | elevated
Produce right from raw | Reject invalid right frames. | elevated
"""

PROFILE = dict(basis='LIMITED', seconds_per_weight=[1, 2, 3],
               review_seconds=[1, 2, 3], integration_seconds=[1, 2, 3],
               observations=[], mode='FIXTURE')


class Decisions(unittest.TestCase):
    def setUp(self):
        for name in ('lead', 'propose', '_request'):
            mock = self.enterContext(patch('aura.providers.' + name))
            self.addCleanup(mock.assert_not_called)

    def test_ask_or_revise_before_reading_history(self):
        with patch('aura.pace.fit') as fit:
            for text, expected in [(BRIEF + 'Constraint: Use {rate}.\nAsk rate: Select? | pcm | wav', 'ASK'),
                                   (BRIEF + 'Unsupported directive', 'REVISE'),
                                   (BRIEF.replace('from raw', 'from lost'), 'REVISE')]:
                result = decisions.decide(text, history=['missing'])
                self.assertEqual(result['action'], expected)
                self.assertNotIn('design', result)
                self.assertFalse(result['dispatched'] or result['approved'])
            fit.assert_not_called()

    def test_deadline_rejects_even_with_fast_history(self):
        result = decisions.decide(BRIEF, history=['missing'], budget=31, window=9999)
        self.assertEqual(result['action'], 'REVISE')
        self.assertTrue(result['issues'])

    def test_choose_less_capacity_when_possible(self):
        original = decisions.decide(BRIEF)
        self.assertEqual(original['selected']['cap'], 2)
        self.assertEqual(original['selected']['forecast']['basis'], 'UNMEASURED')
        self.assertIsNone(original['selected']['forecast']['typical'])
        serial = decisions.decide(BRIEF, window=2880)
        self.assertEqual(serial['selected']['cap'], 1)
        self.assertEqual(serial['first_after_confirmation'], ['a'])
        parallel = decisions.decide(BRIEF, window=2879)
        self.assertEqual(parallel['selected']['cap'], 2)
        self.assertEqual(parallel['first_after_confirmation'], ['a','b'])

    def test_budget_cannot_hide_a_faster_choice(self):
        decision = decisions.decide(BRIEF, cap=2, window=1920, budget=90)
        self.assertEqual(decision['action'], 'PRESENT')
        spec = decision['design']
        self.assertEqual(spec['deadline_minutes'], 90)
        self.assertEqual(spec['planned_cap'], 2)
        self.assertEqual(preview(spec)['scope']['cap'], 2)
        self.assertEqual(preview(spec, budget=31)['status'], 'NEEDS_REVISION')
        with self.assertRaises(ValueError):
            preview(spec, cap=1)

    def test_reject_unsupported_planned_caps(self):
        spec = decisions.decide(BRIEF)['design']
        for value in (None, 3, 0, -1, False, 1.0, '2'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                preview(dict(spec, planned_cap=value))

    def test_hold_before_export_on_insufficient_window(self):
        result = decisions.decide(BRIEF, window=1919)
        self.assertEqual(result['action'], 'HOLD')
        self.assertEqual(result['shortest_high_seconds'], 1920)
        self.assertNotIn('design', result)
        self.assertNotIn('first_after_confirmation', result)
        self.assertTrue(all(not o['fits_window'] for o in result['alternatives']))

    def test_calibration_changes_decision_without_relaxing_limits(self):
        with patch('aura.pace.fit', return_value=PROFILE):
            result = decisions.decide(BRIEF, cap=2, window=33, budget=90, history=['run'], mode='FIXTURE')
            self.assertEqual(result['action'], 'PRESENT')
            selected = result['selected']
            self.assertEqual(selected['cap'], 2)
            self.assertEqual(selected['forecast']['high'], 33)
            self.assertEqual(selected['policy_minutes']['high'], 32)
            self.assertEqual(result['design']['deadline_minutes'], 90)
            self.assertEqual(result['design']['limits']['workers'], 2)
            held = decisions.decide(BRIEF, window=32, history=['run'], mode='FIXTURE')
            self.assertEqual(held['action'], 'HOLD')

    def test_reject_unusable_window_or_mode(self):
        for options in (dict(mode='PROVIDER'), dict(window=False), dict(window=-1),
                        dict(window=2.5), dict(cap=0), dict(budget=True)):
            with self.assertRaises(ValueError):
                decisions.decide(BRIEF, **options)


class Follow(unittest.TestCase):
    def setUp(self):
        self.record = decisions.decide(BRIEF)
        self.state = dict(cap=2, state='OPEN', events=[dict(at=100)], id='queue',
                          plan=dict(scope=dict(recommendation=dict(design_id=digest(self.record['design'])))))
        self.clock = dict(mission='queue', mode='MANUAL', observed_at=200, tasks={}, alerts=[],
                          overall=dict(stage='OPEN', actual_seconds=100, outcome='IN_PROGRESS'),
                          integration='PENDING')
        self.enterContext(patch('aura.pace.observe', return_value=(self.state, self.clock)))

    def run_followup(self):
        return decisions.track(self.record, 'run')

    def test_nonterminal_and_late_work(self):
        self.assertEqual(self.run_followup()['action'], 'MONITOR')
        self.clock['overall']['actual_seconds'] = 1921
        self.assertEqual(self.run_followup()['action'], 'ESCALATE')
        self.clock['overall']['actual_seconds'] = 1
        self.clock['tasks']['a'] = dict(outcome='STALLED')
        self.assertEqual(self.run_followup()['action'], 'ESCALATE')

    def test_expired_join_escalates_without_settling(self):
        self.state.update(state='JOINING', join_until=200)
        self.clock['overall']['stage'] = 'JOINING'
        self.clock['integration'] = 'IN_PROGRESS'
        original = deepcopy(self.state)
        self.assertEqual(self.run_followup()['result'], 'INTEGRATION_LEASE_DUE')
        self.assertEqual(original, self.state)

    def test_stop_overrides_apparent_finish(self):
        self.clock['overall']['stage'] = 'READY_FOR_REVIEW'
        self.clock['integration'] = 'PASS'
        for status in ('CANCELLED', 'FAILED', 'UNVERIFIED'):
            self.clock['overall']['outcome'] = status
            self.assertEqual(self.run_followup()['action'], 'STOP')

    def test_early_late_and_boundaries(self):
        self.clock['overall'].update(stage='READY_FOR_REVIEW', outcome='ON_TIME')
        self.clock['integration'] = 'PASS'
        for seconds, expected in [(959, 'EARLY'), (960, 'ON_TIME'), (1920, 'ON_TIME'), (1921, 'LATE')]:
            self.clock['overall']['actual_seconds'] = seconds
            observed = self.run_followup()
            self.assertEqual(observed['result'], expected)
            self.assertEqual(observed['action'], 'OWNER_REVIEW')
            self.assertFalse(observed['approved'])

    def test_changed_or_wrong_decision(self):
        self.clock['mode'] = 'FIXTURE'
        with self.assertRaisesRegex(ValueError, 'mode'):
            self.run_followup()
        self.clock['mode'] = 'MANUAL'
        self.state['cap'] = 1
        with self.assertRaisesRegex(ValueError, 'selected design'):
            self.run_followup()
        self.record['approved'] = True
        self.record['decision_id'] = digest({k:v for k,v in self.record.items() if k!='decision_id'})
        with self.assertRaisesRegex(ValueError, 'changed'):
            self.run_followup()

    def test_reject_history_from_future_and_self(self):
        for name, when in [('queue', 1), ('past', 100), ('past', 101)]:
            profile = dict(PROFILE, mode='MANUAL', observations=[dict(mission=name, completed_at=when)])
            with patch('aura.pace.fit', return_value=profile):
                self.record = decisions.decide(BRIEF, history=['run'])
                with self.assertRaisesRegex(ValueError, 'completed before'):
                    decisions.track(self.record,'run',['run'])


class CLI(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.brief = self.home / 'requirements.txt'
        self.brief.write_text(BRIEF)
        self.dest = self.home / 'design.json'

    def invoke(self, *args):
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(main(['decide', *map(str, args)]), 0)
        return json.loads(out.getvalue())

    def test_new_file_and_no_overwrite(self):
        for args in (['--window', 1], ['--budget', 1]):
            self.invoke(self.brief, '--write', self.dest, *args)
            self.assertFalse(self.dest.exists())
        view = self.invoke(self.brief, '--write', self.dest)
        self.assertEqual(dialogue.read(self.dest), view['design'])
        with self.assertRaises(FileExistsError):
            self.invoke(self.brief, '--write', self.dest)
        self.assertFalse((self.home / 'run.db').exists())

    def test_real_agreement_and_read_only_observation(self):
        offer = self.invoke(self.brief, '--write', self.dest, '--mode', 'FIXTURE',
                            '--budget', 90, '--cap', 2, '--window', 1920)
        record = self.home / 'forecast.json'
        record.write_text(json.dumps(offer))
        for folder in ('base', 'public', 'private'):
            (self.home / folder).mkdir()
        for n in ('left', 'right'):
            name = 'unit_' + n
            (self.home / ('brief_'+name+'.md')).write_text('Calculate the maximum level.')
            (self.home / 'base' / (name+'.py')).write_text('peak = None')
            for side in ('public', 'private'):
                (self.home / side / ('test_'+name+'.py')).write_text('assert True')
        (self.home / 'private/test_integrated.py').write_text('assert True')
        run = self.home / 'run'
        self.assertEqual(dialogue.begin(run, self.home)['status'], 'AWAITING_CONFIRMATION')
        dialogue.respond(run, 'yes', fixture=True)
        q = Queue(run/'run.db')
        before = q.snapshot()
        self.assertEqual(before['cap'], 2)
        self.assertEqual(self.invoke(run, '--observe', record)['action'], 'MONITOR')
        with self.assertRaises(ValueError):
            self.invoke(run, '--observe', record, '--window', 1)
        self.assertEqual(before, q.snapshot())
