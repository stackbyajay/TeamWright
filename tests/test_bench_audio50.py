"""Offline controls for the frozen audio benchmark. No provider calls."""
import json
import unittest

from aura.bench_audio import CONTEXT, RUBRIC, TASKS, VERSION, grade


class AudioChecks(unittest.TestCase):
    def check(self, task, reply, bits):
        text = json.dumps(reply) if isinstance(reply, dict) else reply
        result = grade(task, text)
        self.assertEqual(result, [c == '1' for c in bits])
        self.assertTrue(all(type(v) is bool for v in result))

    def test_inventory_and_independent_teaching_review(self):
        self.assertEqual(VERSION, 'audio-1')
        self.assertEqual(CONTEXT, 'Our audio ring uses eight slots. The first slot is 0. '
                                  'Indexes increase by one.')
        self.assertEqual(list(TASKS), ['debug', 'design', 'learn', 'teach', 'plan'])
        self.assertEqual(list(RUBRIC), list(TASKS))
        for checks in RUBRIC.values():
            self.assertEqual(len(set(checks)), 5)
        for reply in ['buffer empty click silence delayed prevent', '',
                      'Playback runs out of sound when the computer is busy. '
                      'You might hear a click. A larger buffer gives it more time.']:
            self.assertIsNone(grade('teach', reply))
        with self.assertRaises(ValueError):
            grade('other', '{}')

    def test_debug_correct_and_partial(self):
        for value in ['(i + 1) % 8', '(i+1)&7', '(i - -1) % +8']:
            self.check('debug', dict(expression=value, reason='precedence'), '11111')
        self.check('debug', dict(expression='i+1 % 8', reason='rounding'), '11000')
        self.check('debug', dict(expression='(i+1)%7', reason='precedence'), '10001')
        self.check('debug', dict(expression='i'), '00000')
        self.check('debug', dict(expression='0'), '00100')
        self.check('debug', dict(expression='(i+1)%8'), '11110')
        self.check('debug', dict(expression='(i+1)%(7-i)'), '10000')

    def test_debug_restricted_grammar(self):
        for value in [None, [], {}, 1, 'i()', 'i(1)', 'i ** 1', 'i//1', 'i % 0', 'ii',
                      '__import__("sys").exit()', '(i+1)%8 # comment', '(i+', 'i' * 81]:
            with self.subTest(expression=value):
                self.check('debug', dict(expression=value, reason='precedence'), '00001')

    def test_design(self):
        choices = dict(publish='after', store='release', load='acquire',
                       full='drop_new', empty='silence')
        self.check('design', choices, '11111')
        self.check('design', dict(choices, store='relaxed', full='overwrite'), '10101')
        self.check('design', dict(publish='before', store='relaxed', load='relaxed',
                                  full='overwrite', empty='wait'), '00000')
        self.check('design', {'load': 'acquire'}, '00100')
        self.check('design', dict(choices, unrelated='after'), '00000')

    def test_transfer_both_directions_and_exact_types(self):
        values = {'82': [4, -2], '40': [0, -4], '17': [-3, 3], 'a': 27, 'b': 50}
        self.check('learn', values, '11111')
        self.check('learn', {**values, '40': [False, -4], 'b': 50.0}, '10110')
        self.check('learn', {'82': [4, -2], '17': [3, -3], 'a': '27', 'b': 50}, '10001')
        self.check('learn', {'82': [8, 2], '40': [4, 0], '17': [1, 7], 'a': 23, 'b': 14},
                   '00000')

    def test_plan_orders_and_missing_steps(self):
        for order in ['RFUIS', 'RFIUS']:
            self.check('plan', dict(order=list(order), accept='all'), '11111')
        self.check('plan', dict(order=list('FRUSI'), accept='any'), '01100')
        self.check('plan', dict(order=list('RFI'), accept='all'), '10101')
        self.check('plan', dict(order=list('SIUFR'), accept='unit'), '00000')
        for order in ['RFUIS', list('RFUISS'), list('RFUISX'), [[]], [1, {}], None]:
            self.check('plan', dict(order=order, accept='all'), '00001')

    def test_malformed_responses_are_not_repaired(self):
        for task in ['debug', 'design', 'learn', 'plan']:
            for value in [None, [], 3, '', '[]', 'true', 'null', '{}', '{', '{"a":27}garbage',
                          '{"a":55,"a":27}', '{"a":27,"b":NaN}', '{"a":27,"b":Infinity}',
                          '```json\n{"a":27}\n```', '[' * 3000 + ']' * 3000, ' ' * 9000]:
                with self.subTest(task=task, sample=str(value)[:50]):
                    self.check(task, value, '00000')
