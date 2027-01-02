"""Keep adoption and later roadmap progress independently accountable."""
import unittest

from tools import adoption


class Roadmap(unittest.TestCase):
    def setUp(self):
        # Stable fixture independent of future revisions and their actual marks.
        items = [f'| {key} | 0.8.43 | [x] behavior | evidence |'
                 for key in sorted(adoption.REQUIRED)]
        milestones = [f'| R{v} | 0.8.{v} | [ ] work | criteria |' for v in range(44, 49)]
        self.text = '\n'.join(['**v0.8.43 · Revision 1 · frozen**', *items,
                               '## Roadmap', *milestones, '## Revision log',
                               '| 0.8.43 | 1 | scope | tests | unchanged |', ''])

    def test_milestone_has_its_own_denominator(self):
        old = adoption.validate(self.text, '0.8.43')
        self.assertEqual((old['items'], old['completed']), (13, 13))
        self.assertEqual(old['roadmap'], {'items': 5, 'completed': 0})
        current = self.text.replace('**v0.8.43', '**v0.8.44').replace('[ ]', '[x]', 1)
        current += '| 0.8.44 | 1 | blind comparison | evidence | unchanged |\n'
        new = adoption.validate(current, '0.8.44', self.text)
        self.assertEqual(new['roadmap'], {'items': 5, 'completed': 1})
        self.assertEqual((new['items'], new['completed']), (13, 13))

    def test_missing_duplicate_mistargeted_or_empty_milestone(self):
        for replacement in ('', '| R45 | 0.8.44 | [ ] work | criteria |',
                            '| R44 | 0.8.45 | [ ] work | criteria |',
                            '| R44 | 0.8.44 | [ ] work |   |'):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                adoption.validate(self.text.replace('| R44 | 0.8.44 | [ ] work | criteria |',
                                                    replacement), '0.8.43')

    def test_no_credit_for_future_work(self):
        with self.assertRaisesRegex(ValueError, 'future milestone'):
            adoption.validate(self.text.replace('[ ]', '[x]', 1), '0.8.43')

    def test_missing_or_duplicate_roadmap_heading(self):
        for replacement in ('', '## Roadmap\n## Roadmap'):
            with self.subTest(heading=replacement), self.assertRaises(ValueError):
                adoption.validate(self.text.replace('## Roadmap', replacement), '0.8.43')
