"""Real project handoff, interruptions, corrections and no release on stale approval."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from aura import conversation as lead, dialogue, intake, requirement_repair
from aura.__main__ import main
from aura.engineering import ROOT
from aura.queue import Queue


WARNING = 'Can you show a warning when the battery drops below 20%?'
FULL = WARNING + ' Keep music playing.'
SHEETS = ('Each event adds new pages. Each pad contains 10 pages. Each box contains 6 pads. '
          'Show 3 credits per whole pad in the current box.')


class Discussion(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.home = self.folder/'lead'
        self.packet = self.folder/'input.json'
        self.job = dict(name='stationery', requirement=SHEETS, stages=['feed', 'pads', 'mark'],
                        files={'feed.py': 'def feed(s,e): return s+e',
                               'pads.py': 'def pads(x): return x//10',
                               'mark.py': 'def mark(x): return 3*x'},
                        cases=[[0, [1, 9, 49, 1, 10], [0, 3, 15, 0, 3]], [59, [1, 99], [0, 9]]])
        self.packet.write_text(json.dumps(self.job))

    def turn(self, message, number=None, **kwargs):
        if number is None:
            number = lead.current(self.home)['turn']
        return lead.reply(self.home, message, turn=number, **kwargs)

    def blocked(self):
        with self.assertRaises(ValueError):
            self.turn('yes')
        for path in ['work.json','result.json','repair','outbox','run.db']:
            self.assertFalse((self.home/path).exists())

    def test_complete_request_skips_questions(self):
        view = lead.begin(self.home, FULL)
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertEqual(view['questions'], {})
        self.assertIn('19%', view['facts']['example'])
        self.assertEqual(lead.current(self.home), view)
        self.assertFalse((self.home/'work.json').exists())
        self.assertEqual(self.turn('Go ahead.')['status'], 'BRIEF_READY')
        self.assertEqual(lead.confirmed(self.home)['approved_turn'], 1)
        with self.assertRaises(ValueError):
            self.turn('yes')

    def test_answers_never_approve_or_overwrite(self):
        initial = lead.begin(self.home, WARNING)
        self.assertEqual(list(initial['questions']), ['preserve'])
        self.blocked()
        self.assertEqual(self.turn('I need more time to decide.')['status'], 'PAUSED')
        self.assertEqual(self.turn('Hold off.')['status'], 'PAUSED')
        self.blocked()
        self.assertEqual(self.turn('resume')['status'], 'NEEDS_INPUT')
        self.assertEqual(self.turn('Keep music playing.')['status'], 'AWAITING_CONFIRMATION')
        self.assertFalse((self.home/'work.json').exists())
        changed = self.turn('Actually, when it drops below 15%.')
        self.assertIn('battery drops below 15%', changed['restatement'])
        self.assertIn('14%', changed['restatement'])
        self.assertNotIn('20%', changed['restatement'])
        self.assertNotIn('19%', changed['restatement'])
        extra = self.turn('Also keep voice calls connected.')
        self.assertIn('music', extra['facts']['preserve'])
        self.assertIn('calls', extra['facts']['preserve'])
        with self.assertRaisesRegex(ValueError, 'older turn'):
            self.turn('yes', changed['turn'])

    def test_contradictory_thresholds_and_clarification(self):
        view = lead.begin(self.home, FULL + ' It should warn below 30%.')
        self.assertIn('when', view['questions'])
        self.blocked()
        recap = self.turn('When it drops below 30%.')
        self.assertIn('29%', recap['restatement'])
        self.assertNotIn('20%', recap['restatement'])
        self.turn('Is 30% included?')
        self.blocked()

    def test_keep_or_overwrite_needs_a_choice_then_confirmation(self):
        request = ('For the gallery catalogue, add the room code to the start of the display title '
                   'whenever a piece goes on display. We need the original title field left untouched. '
                   'We also need the original title field overwritten with the new display title. '
                   'So a piece called Drift going up in R3 would show as R3 - Drift on the wall list.')
        for folder, answer, chosen, stale in [
            ('keep', 'Keep it unchanged.', 'Keep the original title field unchanged.', 'overwrite'),
            ('write', 'Overwrite the original title field.', 'Overwrite the original title field '
             'with the new display title.', 'unchanged')
        ]:
            with self.subTest(answer=answer):
                self.home = self.folder/folder
                initial = lead.begin(self.home, request)
                self.assertEqual(initial, lead.preview(request))
                self.assertEqual(initial['status'], 'NEEDS_INPUT')
                self.assertEqual(list(initial['questions']), ['preserve'])
                self.assertIn('original title field', initial['prompt'])
                self.assertIn('overwrite', initial['prompt'])
                self.assertNotIn('original title field', initial['restatement'])
                self.blocked()
                for unclear in ('Both.', 'Keep it and overwrite it.', 'Overwrite the other field.'):
                    view = self.turn(unclear)
                    self.assertEqual(view['prompt'], initial['prompt'])
                    self.assertFalse(view['dispatched'])
                    self.blocked()
                recap = self.turn(answer)
                self.assertEqual(recap['status'], 'AWAITING_CONFIRMATION')
                self.assertFalse(recap['dispatched'])
                self.assertIn(chosen, recap['restatement'])
                self.assertIn('R3 - Drift', recap['restatement'])
                self.assertNotIn(stale, recap['restatement'].lower())
                self.assertFalse((self.home/'work.json').exists())
                self.assertEqual(self.turn('yes')['status'], 'BRIEF_READY')
                brief = lead.confirmed(self.home)
                self.assertEqual(brief['constraints'], [chosen])
                self.assertEqual(brief['outcome'], recap['restatement'])
                self.assertNotIn('overwritten', brief['goal'])

    def test_direct_conflict_keeps_other_safeguards(self):
        request = ('Export the list when I save. Preserve the archive. '
                   'Keep the file intact but overwrite the file. '
                   'For example, a new item should appear in the list.')
        self.assertEqual(lead.begin(self.home, request)['status'], 'NEEDS_INPUT')
        view = self.turn('Overwrite it.')
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertIn('Preserve the archive.', view['restatement'])
        self.assertIn('Overwrite the file.', view['restatement'])
        self.assertNotIn('intact', view['restatement'])

    def test_preserving_a_different_item_does_not_block_overwrite(self):
        request = ('Export the list when I save. Keep the archive intact. Overwrite the file. '
                   'For example, a new item should appear in the list.')
        view = lead.begin(self.home, request)
        self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.assertIn('Keep the archive intact.', view['restatement'])
        self.assertIn('Overwrite the file.', view['restatement'])

    def test_mixed_approval_or_unknown_correction_never_starts(self):
        lead.begin(self.home, FULL)
        self.turn('Yes, but there is another problem.')
        self.blocked()
        self.assertEqual(self.turn(WARNING, replace=True)['status'], 'NEEDS_INPUT')
        self.turn('No, change it to 30%.')
        self.blocked()
        self.assertEqual(self.turn(FULL, replace=True)['status'], 'AWAITING_CONFIRMATION')

    def test_only_missing_facts_are_requested(self):
        a = lead.begin(self.home, 'Export the playlist. Leave my original songs unchanged.')
        self.assertEqual(list(a['questions']), ['when', 'example'])
        b = self.turn('When I tap Save.')
        self.assertEqual(list(b['questions']), ['example'])
        self.blocked()
        c = self.turn('With five songs I should get five rows.')
        self.assertEqual(c['status'], 'AWAITING_CONFIRMATION')
        self.assertFalse((self.home/'work.json').exists())

    def test_inconsistent_examples_never_reach_repair(self):
        self.job['requirement'] += ' Keep the total pages since startup.'
        self.job['cases'][0][2][1] = 4
        self.packet.write_text(json.dumps(self.job))
        view = lead.begin(self.home, exercise=self.packet)
        self.assertEqual(view['status'], 'NEEDS_REVISION')
        self.blocked()

    def test_unsupported_constraints_cannot_start_counter(self):
        self.job['requirement'] += ' Keep the total pages since startup. Stop after 50 events.'
        self.packet.write_text(json.dumps(self.job))
        view = lead.begin(self.home, exercise=self.packet)
        self.assertNotEqual(view['status'], 'AWAITING_CONFIRMATION')
        self.blocked()

    def test_uncertain_reply_is_not_a_storage_choice(self):
        lead.begin(self.home, exercise=self.packet)
        for message in ['Keep current behaviour.', 'I need to ask our current supervisor.',
                        'I have no idea what the total should be.', 'Keep the total and change each pad to 7.']:
            with self.subTest(message=message):
                self.turn(message)
                self.blocked()

    def test_changed_input_and_turn_damage(self):
        lead.begin(self.home, exercise=self.packet)
        self.turn('Only the current box.')
        self.job['files']['mark.py'] += '\n'
        self.packet.write_text(json.dumps(self.job))
        self.blocked()
        (self.home/'discussion/000001.json').unlink()
        with self.assertRaisesRegex(ValueError, 'conversation changed'):
            lead.current(self.home)

    def test_crash_reservation_and_concurrent_confirmations(self):
        lead.begin(self.home, exercise=self.packet)
        self.turn('Keep the total.')
        with patch.object(requirement_repair, 'run', side_effect=KeyboardInterrupt) as run:
            with self.assertRaises(KeyboardInterrupt):
                self.turn('yes')
            self.assertEqual(lead.current(self.home)['status'], 'RESERVED')
            with self.assertRaises(ValueError):
                self.turn('yes')
            run.assert_called_once()
        self.home = self.folder/'second'
        lead.begin(self.home, exercise=self.packet)
        self.turn('Keep the total.')
        def approve(_):
            try:
                return self.turn('yes', 2)['status']
            except ValueError:
                return 'rejected'
        with ThreadPoolExecutor(2) as workers:
            self.assertCountEqual(workers.map(approve, range(2)), ['AWAITING_REVIEW','rejected'])
        self.assertEqual(dialogue.read(self.home/'result.json')['attempts'], 1)

    def test_approved_brief_is_bound_to_project_and_outbox(self):
        project = self.folder/'project'
        shutil.copytree(ROOT/'examples/capture_recovery', project)
        self.home = project/'discussion'
        request = ('Export PCM packets to a WAV file when capture ends. Preserve the original channels. '
                   'For example, a stereo input should give a stereo WAV file.')
        lead.begin(self.home, request)
        scope = dialogue.read(project/'scope.json')
        for key in ('outcome','constraints','acceptance'):
            scope.pop(key)
        scope['discussion'] = 'discussion'
        (project/'scope.json').write_text(json.dumps(scope))
        with self.assertRaises(ValueError):
            intake.prepare(project)
        self.turn('yes')
        brief = lead.confirmed(self.home)
        with self.assertRaisesRegex(ValueError, 'mission goal'):
            intake.prepare(project)
        mission = dialogue.read(project/'mission.json')
        mission['goal'] = brief['goal']
        (project/'mission.json').write_text(json.dumps(mission))
        run = self.folder/'project-run'
        view = dialogue.begin(run, project, answers={'max_gap':'2'})
        self.assertEqual(view['restatement'], brief['outcome'])
        self.assertFalse((run/'run.db').exists())
        dialogue.respond(run,'yes')
        approved = Queue(run/'run.db').snapshot()['plan']['scope']
        self.assertEqual(approved['acceptance'], brief['acceptance'])
        self.assertEqual(approved['constraints'], brief['constraints'])
        self.assertIn('stereo WAV', next((run/'outbox').glob('*.json')).read_text())
        (self.home/'work.json').write_text('{}')
        with self.assertRaisesRegex(ValueError, 'confirmed brief'):
            intake.prepare(project)

    def test_entry_points_produce_the_same_recap(self):
        with patch('aura.providers.lead') as provider:
            for args in [['brief', FULL], ['design','--goal', FULL], ['discuss',str(self.home),'--request',FULL,'--json']]:
                with redirect_stdout(StringIO()) as out:
                    main(args)
                self.assertEqual(json.loads(out.getvalue()), lead.preview(FULL))
            provider.assert_not_called()

    def test_two_exclusive_conditions_have_no_default(self):
        for left, right in [('when the lid is open','when the lid is closed'),
                            ('in manual mode', 'in quiet mode')]:
            with self.subTest(right=right):
                self.home = self.folder/left
                request = (f'Show the fan button only {left}. Show it only {right}. '
                           'Leave the speed alone. For instance, an idle fan should show a grey button.')
                ask = lead.begin(self.home, request)
                self.assertEqual(list(ask['questions']), ['when'])
                self.assertIn(right, ask['prompt'])
                self.blocked()
                view = self.turn(f'Only {right}.')
                self.assertEqual(view['status'], 'AWAITING_CONFIRMATION')
                self.assertIn(right, view['restatement'])
                self.assertNotIn(left, view['restatement'])
                self.assertIn('speed', view['restatement'])

    def test_doubt_cancels_offer_and_revision_requires_new_yes(self):
        lead.begin(self.home, FULL)
        self.turn('Not sure.')
        self.blocked()
        self.turn('resume')
        self.turn('What happens at the limit?')
        self.blocked()
        self.assertEqual(self.turn(FULL, replace=True)['status'], 'AWAITING_CONFIRMATION')
        self.assertFalse((self.home/'work.json').exists())

    def test_interactive_command_preserves_a_question_across_eof(self):
        with redirect_stdout(StringIO()) as out, patch('builtins.input', side_effect=['yes',EOFError]):
            main(['discuss', str(self.home),'--exercise',str(self.packet),'--chat'])
        self.assertIn('answer the question first', out.getvalue())
        self.assertEqual(lead.current(self.home)['status'],'NEEDS_INPUT')
        self.blocked()

    def test_stored_session_from_both_cli_previews(self):
        for args in [['brief', FULL], ['design','--goal',FULL]]:
            session = self.folder / args[0]
            with redirect_stdout(StringIO()) as out:
                main([*args,'--session',str(session)])
            self.assertEqual(lead.current(session), json.loads(out.getvalue()))
            self.assertFalse((session/'work.json').exists())

    def test_unrecognised_request_asks_instead_of_failing(self):
        offer = lead.begin(self.home, 'Something about the blue widget.')
        self.assertEqual(offer['status'], 'NEEDS_INPUT')
        self.assertEqual(next(iter(offer['questions'])), 'goal')
        self.blocked()

    def test_an_extra_start_condition_requires_a_choice(self):
        s = lead.begin(self.home, 'Start recording as soon as a cable is attached, even on battery power. '
                       'Wait until mains power returns before starting. Keep the filename unchanged. '
                       'For example, a stereo source should create a stereo file.')
        self.assertIn('when', s['questions'])
        self.blocked()
        final = self.turn('Wait until both the cable and mains power are connected.')
        self.assertEqual(final['status'], 'AWAITING_CONFIRMATION')
        self.assertNotIn('battery', final['restatement'])
        self.assertIn('both the cable and mains', final['restatement'])

    def test_display_location_is_not_a_second_trigger(self):
        view = lead.preview('Put an icon on the dashboard. I want it to appear when the fan starts.')
        self.assertEqual(list(view['questions']), ['preserve', 'example'])
        self.assertNotIn('on the dashboard', view['facts']['when'])
        self.assertEqual(view['restatement'].count('when the fan starts'), 1)
