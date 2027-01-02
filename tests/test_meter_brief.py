"""The display and the saved count can have different lifetimes."""
import unittest

from aura.meter_brief import parse, storage_answer
from aura.requirement_reader import read


BASE = ("Each delivery adds more sheets. Twelve sheets make a pad and 9 pads fill one carton. "
        "Show 2 credits per finished pad in the current carton.")
RUNNING = " Keep a running count of sheets across all cartons."
LOCAL = " Save only the sheets in the open carton."


class MeterBriefTests(unittest.TestCase):
    def test_same_display_different_saved_count(self):
        for clause, state, kept in [(RUNNING, 'total', 108), (LOCAL, 'cyclic', 0)]:
            with self.subTest(clause=clause):
                request = BASE + clause
                plan = parse(request)
                rule = read(plan['requirement'], initial_supplied=True)
                self.assertEqual((rule['state'], rule['middle']), (state, 'cyclic'))
                self.assertEqual((rule['span'], rule['units']), (108, 9))
                self.assertIsNone(plan['question'])
                self.assertIn(f'keep {kept} sheets', plan['example'])
                self.assertIn('0 credits', plan['example'])
                self.assertTrue(all(sentence in request for sentence in plan['evidence']))
                self.assertNotIn('%', plan['requirement'])

    def test_factor_before_unit_and_reversed_order(self):
        request = ("I need the screen to show the badges for full boxes in the active tray. "
                   "A tray holds seven boxes. A box holds 8 cards. Every new scan adds cards. "
                   "For each finished box, award 3 badges. Keep the lifetime card count.")
        plan = parse(request)
        self.assertEqual((plan['raw'], plan['small'], plan['group'], plan['output']),
                         ('card', 'box', 'tray', 'badge'))
        self.assertEqual((plan['width'], plan['size'], plan['factor']), (8, 7, 3))

    def test_closing_condition_and_rate_with_an_earlier_noun(self):
        request = ("Every delivery adds pins. A bundle takes 11 pins. A bin closes when all 6 "
                   "bundles are full. Save only the pins in the open bin. Report the full bundles "
                   "in the open bin. Send tags for those bundles, 2 per full bundle.")
        plan = parse(request)
        self.assertEqual((plan['width'], plan['size'], plan['factor']), (11, 6, 2))
        self.assertEqual(plan['output'], 'tag')

    def test_missing_and_inconsistent_storage_need_a_decision(self):
        for text in [BASE, BASE + RUNNING + LOCAL, BASE + ' Keep the total or reset each time?']:
            with self.subTest(text=text):
                pending = parse(text)
                self.assertIn('carton', pending['question'])
                self.assertTrue(all(pending[k] is None for k in
                                    ('storage', 'requirement', 'preserve', 'example')))
                self.assertEqual(parse(text, 'current')['storage'], 'current')
                self.assertEqual(parse(text, 'total')['storage'], 'total')

    def test_answer_must_pick_one_option(self):
        for text in ['yes', 'not the total', 'current or total', 'maybe current', 'this is fine', '?']:
            self.assertIsNone(storage_answer(text), text)
        self.assertEqual(storage_answer('Only the current carton.'), 'current')
        self.assertEqual(storage_answer('Keep the cumulative count.'), 'total')

    def test_decline_unrelated_and_conflicting_conversions(self):
        for request in [BASE + ' Another carton holds 8 pads.', BASE + ' Each pad holds 13 sheets.',
                        BASE.replace('pads', 'balls'), BASE.replace('2 credits', 'half a credit'),
                        BASE.replace('finished', 'partial'), BASE.replace('adds', 'subtracts'),
                        BASE.replace('current', 'previous'), BASE.replace('Twelve', '10.2'),
                        BASE.replace('Twelve', 'twenty-five'), BASE.replace('Twelve', 'No more than twelve'), BASE.replace('Show', 'Do not show'),
                        BASE.replace('2 credits', '3 sheets'), BASE.replace('2 credits', '0 credits'),
                        'Please sort the invoice list by date.']:
            with self.subTest(request=request):
                self.assertIsNone(parse(request + LOCAL))
