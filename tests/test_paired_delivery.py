import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from aura import conversation, goal_reader, paired_delivery


class TimeAndExamples(unittest.TestCase):
    @staticmethod
    def message(when):
        return (f'Send the report at {when}. Keep the original file unchanged. '
                'For example, Alice should receive one copy.')

    def test_valid_hours(self):
        for value in ("8", "8 o'clock", "8 AM", "9:04 pm", "11 pm", "12 PM", "00:00", "09:05", "17:30", "23:59"):
            with self.subTest(value=value):
                result = conversation.preview(self.message(value))
                self.assertEqual(result['status'], 'AWAITING_CONFIRMATION')
                self.assertEqual(result['restatement'].count('at '+value), 1)
                self.assertFalse(result['dispatched'])

    def test_invalid_hours_and_other_numbers(self):
        for value in ("00 PM", "17 PM", "17:30 AM", "24:00", "8:75", "9:1", "12th Street", "work"):
            with self.subTest(value=value):
                result = conversation.preview(self.message(value))
                self.assertIn('when', result['questions'])
                self.assertFalse(result['dispatched'])

    def test_no_early_approval_or_rejected_time_in_recap(self):
        with TemporaryDirectory() as folder:
            home = Path(folder)
            first = conversation.begin(home, self.message('17 PM'))
            with self.assertRaises(ValueError):
                conversation.reply(home,'yes',turn=first['turn'])
            again = conversation.reply(home,'at 25:45',turn=first['turn'])
            self.assertIn('when',again['questions'])
            recap = conversation.reply(home,'at 17:30',turn=again['turn'])
            self.assertEqual(recap['status'],'AWAITING_CONFIRMATION')
            self.assertNotIn('17 PM',recap['restatement'])
            self.assertEqual(recap['restatement'].count('17:30'), 1)
            self.assertFalse((home/'work.json').exists())
            self.assertEqual(conversation.reply(home,'yes',turn=recap['turn'])['status'],'BRIEF_READY')

    def test_correcting_a_time_keeps_recipients(self):
        with TemporaryDirectory() as home:
            view = conversation.begin(home,self.message("17 PM to Alice and Bob"))
            view = conversation.reply(home, "At 34.", turn=view['turn'])
            self.assertIn('when',view['questions'])
            view = conversation.reply(home, "5 PM", turn=view['turn'])
            self.assertEqual(view['status'],'AWAITING_CONFIRMATION')
            self.assertIn('to Alice and Bob',view['restatement'])
            self.assertIn('5 PM',view['restatement'])
            self.assertNotIn('17 PM',view['restatement'])

    def test_aspect_ratio_is_not_a_time(self):
        view = conversation.preview("Show the video at a 16:9 ratio whenever I export. "
                                    "Keep the file intact. For example, a sample clip should show no bars.")
        self.assertEqual(view['status'],'AWAITING_CONFIRMATION')
        self.assertIn('16:9',view['restatement'])

    def test_two_disputes_require_two_answers(self):
        with TemporaryDirectory() as home:
            start = conversation.begin(home, 'Export the list when I save. Keep the file. '
                'Overwrite the file. Keep the index. Overwrite the index. '
                'For example, Alice should receive one copy.')
            second = conversation.reply(home, 'Keep it.', turn=start['turn'])
            self.assertIn('index', second['prompt'])
            self.assertEqual(second['status'],'NEEDS_INPUT')
            final = conversation.reply(home,'Overwrite it.',turn=second['turn'])
            self.assertEqual(final['status'],'AWAITING_CONFIRMATION')
            self.assertIn('Keep the file unchanged.',final['restatement'])
            self.assertIn('Overwrite the index.',final['restatement'])
            self.assertFalse((Path(home)/'work.json').exists())

    def test_different_kinds_of_conflict_require_a_clear_replacement(self):
        with TemporaryDirectory() as home:
            view = conversation.begin(home, 'Export the list when I save. Keep the archive but delete the archive. '
                'Keep the file. Overwrite the file. For example, Alice should receive one copy.')
            result = conversation.reply(home, 'Keep it.', turn=view['turn'])
            self.assertIn('replace the request', result['prompt'])
            self.assertEqual(result['status'],'NEEDS_INPUT')

    def test_out_of_range_threshold_does_not_create_example(self):
        for comparison in ['below', 'under', 'above', 'at least', 'at most']:
            for value in [101,999]:
                actual = goal_reader.complete(dict(goal='Send an SMS', when=f'usage is {comparison} {value}%'), {})
                self.assertNotIn('example',actual[0])
                self.assertIn('example',actual[1])
        valid = goal_reader.complete(dict(goal='Send an SMS',when='usage is below 100%'), {})
        self.assertEqual(valid[0]['example'],'At 99%, send an SMS')


class Handoff(unittest.TestCase):
    def test_tester_visibility_and_immutable_suite(self):
        draft={'core':'draft-only', 'cli':'draft-cli'}
        for arm in paired_delivery.ARMS:
            text,_=paired_delivery.build('brief',arm,'test',{'draft':draft})
            self.assertEqual('draft-only' in text,arm=='solo')
            prior=dict(draft=draft,test={'tests':'frozen'})
            integrate,_=paired_delivery.build('brief',arm,'final',prior)
            self.assertIn('draft-only',integrate)
            self.assertIn('frozen',integrate)
            prior['final']=dict(core='final',cli='new',readme='manual')
            self.assertEqual(paired_delivery.delivery(prior)['tests'],'frozen')
            prior['final']['tests']='weaker'
            with self.assertRaises(ValueError):
                paired_delivery.delivery(prior)

    def test_no_out_of_order_final(self):
        for arm in paired_delivery.ARMS:
            with self.assertRaises(ValueError):
                paired_delivery.build('brief',arm,'final',{})
