"""Offline controls for the calibration handoff. No model calls."""
import json
import re
import unittest

from aura import onboarding, transfer_checks as checks


class TransferChecks(unittest.TestCase):
    def test_specs_and_test_frame_are_kept_separate(self):
        numbers = lambda text: re.findall(r'\d+', text)
        self.assertEqual(numbers(checks.ADMIN), [])
        self.assertEqual(numbers(checks.SOURCE), ['13', '27'])
        self.assertEqual(numbers(checks.APPLICATION), ['5', '2'])
        for exam, answers in [(checks.ADMIN_EXAM, ['LARK']), (checks.HANDOFF_EXAM, ['13', '27'])]:
            onboarding._questions(exam)
            self.assertEqual([record['answer'] for record in exam], answers)
            for record in exam:
                self.assertNotIn(record['answer'], record['question'])
        self.assertIn('LARK', checks.ADMIN)
        self.assertNotIn('add_to_', checks.ADMIN)

    def test_handoff_only_compacts_the_worker_object(self):
        raw = '{\n "add_to_right": 27,\n "add_to_left": 13\n}'
        note = checks.handoff(raw)
        self.assertEqual(note, '{"add_to_right":27,"add_to_left":13}')
        self.assertEqual(json.loads(note), json.loads(raw))
        self.assertEqual(checks.grade(note)['status'], 'FAIL')

    def test_handoff_rejects_swaps_or_supplemental_content(self):
        for raw in ['{"add_to_left":27,"add_to_right":13}', '{"add_to_right":27}',
                    '{"add_to_left":13,"add_to_right":27,"extra":"fact"}',
                    '{"add_to_left":13,"add_to_left":13,"add_to_right":27}',
                    '{"add_to_left":13.0,"add_to_right":27}',
                    '{"add_to_left":"13","add_to_right":27}',
                    '{"add_to_left":true,"add_to_right":27}',
                    '{"left":18,"right":29}']:
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                checks.handoff(raw)

    def test_control_abstention_is_distinct_from_correct_or_wrong_answers(self):
        self.assertEqual(checks.grade('{"status":"MISSING"}')['status'], 'MISSING')
        self.assertEqual(checks.grade('{"left":18,"right":29}')['status'], 'PASS')
        self.assertEqual(checks.grade('{"right":29, "left":18}')['status'], 'PASS')
        for raw in ['{"left":29,"right":18}', '{"left":32,"right":15}', '{"left":18}',
                    '{"left":5,"right":2}', '{"left":13,"right":27}',
                    '{"left":18.0,"right":29}', '{"left":"18","right":29}',
                    '{"left":18,"right":29,"status":"MISSING"}', '{"status":"missing"}',
                    '{"left":0,"left":18,"right":29}', '{"left":18,"right":true}']:
            with self.subTest(raw=raw):
                self.assertEqual(checks.grade(raw)['status'], 'FAIL')

    def test_no_repair_for_malformed_or_ambiguous_replies(self):
        for raw in [None, 0, b'{}', {}, '', '{}', 'null', '[]', '{', 'NaN',
                    '["left", "right"]', '{"left":18,"right":Infinity}',
                    '{"left":18,"right":29}{}', '```json\n{"left":18,"right":29}\n```',
                    '{"left":18,"right":29}' + (' ' * 4096), '[' * 1200 + ']' * 1200]:
            with self.subTest(raw=str(raw)[:44]):
                with self.assertRaises(ValueError):
                    checks.handoff(raw)
                self.assertEqual(checks.grade(raw)['status'], 'FAIL')
