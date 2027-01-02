"""Check assignment coverage and model-order-neutral evidence comparisons."""
from copy import deepcopy
from unittest import TestCase

from aura.arena_compose import choose, combine, parts


NAMES = ['load', 'group', 'rank', 'evaluate']
A = 'def load(n: int = -1) -> list[int]: return [n]'
B = 'def group(xs):\n    import math\n    return math.fsum(xs)'
C = 'def rank(xs): return sorted(xs)'
D = 'def evaluate(n): return group(rank(load(n)))'


class Composition(TestCase):
    def test_out_of_order_submissions_use_named_ownership(self):
        first = parts(C+'\n'+A, NAMES, 'AC')
        second = parts(D+'\n'+B, NAMES, 'DB')
        self.assertEqual(first, {'A': A, 'C': C})
        selected = {**second, **first}
        assembled = combine(selected)
        self.assertEqual(assembled, '\n\n\n'.join([A, B, C, D])+'\n')
        self.assertEqual(parts(assembled, NAMES), selected)

    def test_unicode_multiline_and_detached_comments(self):
        left = 'def café(x): return "香り"'
        right = 'def group(xs):\n    return """αβ\ndef rank(xs): pass\n終"""'
        raw = '# header\n'+left+'  # omit\n# between\n'+right+'\n# last'
        names = ['café', *NAMES[1:]]
        fields = parts(raw, names, 'AB')
        self.assertEqual(fields, {'A': left, 'B': right})
        fields.update(C=C, D=D)
        self.assertEqual(parts(combine(fields), names), fields)

    def test_literal_defaults_and_local_helpers(self):
        source = ('def load(xs: tuple[str, ...] | None = None, /, *, limit=2):\n'
                  '    def take():\n        return xs[:limit]\n'
                  '    return take() if xs else []')
        self.assertEqual(parts(source, NAMES, 'A'), {'A': source})

    def test_missing_extra_duplicated_or_unassigned_functions(self):
        for text, slots in [(A, 'AB'), (A+'\n'+B, 'A'), (C, 'D'), (A+'\n'+A, 'A')]:
            with self.subTest(slots=slots), self.assertRaises(ValueError):
                parts(text, NAMES, slots)

    def test_reject_module_actions_and_dynamic_signatures(self):
        for text in ['import os\n'+A, A+'\nload()', 'print(1)\n'+A, '@f\n'+A,
                     'async def load(x): return x', 'def load(x=f()): pass',
                     'def load(*, x=set()): pass', 'def load(x: int=f): pass',
                     'def load(x: f()): pass', 'def load(x) -> f(): pass',
                     'def load(*xs: f()): pass', 'def load(**kw: f()): pass',
                     'def load(x: other.name): pass', 'def load(x, /, y=[g()]): pass']:
            with self.subTest(text=text), self.assertRaises(ValueError):
                parts(text, NAMES, 'A')

    def test_invalid_source_and_invalid_control_flow(self):
        for bad in ['', ' ', '# no definition', None, 'def load(x', 'def load(x, x): pass',
                    'def load(x): break', 'def load(x): nonlocal value', b'bytes', A+'\x00']:
            with self.subTest(text=bad), self.assertRaises(ValueError):
                parts(bad, NAMES, 'A')

    def test_identifiers_and_slot_contract(self):
        for names in [None, ['load']*4, NAMES[:3], ['load', 3, [], 'x'],
                      ['load', 'return', 'c', 'd'], ['load', '_other', 'c', 'd'],
                      ['load', 'n-1', 'c', 'd'], ['load', 'ｌoad', 'c', 'd']]:
            with self.subTest(names=names), self.assertRaises(ValueError):
                parts(A, names, 'A')
        for slots in ['AA', 'a', 'E', [], '', None]:
            with self.subTest(slots=slots), self.assertRaises(ValueError):
                parts(A, NAMES, slots)

    def test_combine_rechecks_whole_definitions_and_name_uniqueness(self):
        normal = dict(A=A, B=B, C=C, D=D)
        for bad in [[], dict(A=A), dict(normal, E=C), dict(normal, A=C),
                    dict(normal, B='pass'), dict(normal, A=A+'\n'+B),
                    dict(normal, A=A+'\nload()')]:
            with self.assertRaises(ValueError):
                combine(bad)


class Selection(TestCase):
    def setUp(self):
        self.public = {side: {slot: [2, 2] for slot in 'ABCD'} for side in 'xy'}
        self.votes = [dict.fromkeys('ABCD', 'tie') for _ in range(2)]

    def test_public_quality_beats_unanimous_judges(self):
        self.public['x']['A'] = [0, 2]
        self.public['y']['B'] = [1, 2]
        for row in self.votes:
            row.update(A='x', B='y')
        choice = choose(self.public, self.votes)
        self.assertEqual(choice['owners'], dict(A='y', B='x', C='x', D='y'))
        self.assertEqual(choice['why'], dict(A='public', B='public', C='tie_break', D='tie_break'))
        self.assertEqual(choice['disagreements'], 0)

    def test_one_vote_beats_abstention_and_conflicts_use_fixed_order(self):
        self.votes = [dict(A='y', B='x', C='y', D='y'), dict(A='tie', B='x', C='x', D='x')]
        snapshot = deepcopy((self.public, self.votes))
        choice = choose(self.public, self.votes)
        self.assertEqual(choice, dict(owners=dict(A='y', B='x', C='x', D='y'),
                         why=dict(A='votes', B='votes', C='tie_break', D='tie_break'),
                         disagreements=3))
        self.assertEqual(choose(self.public, self.votes[::-1]), choice)
        self.assertEqual((self.public, self.votes), snapshot)

    def test_missing_or_malformed_ballot(self):
        row = self.votes[0]
        for bad in [None, [], [row], [row]*3, [row, None], [row, {}],
                    [row, dict(row, E='x')], [row, dict(row, B='X')],
                    [row, dict(row, D=['x'])], [row, dict(row, C=True)]]:
            with self.subTest(votes=bad), self.assertRaises(ValueError):
                choose(self.public, bad)

    def test_malformed_checks_or_incompatible_totals(self):
        for count in [[1], [1, 2, 3], [2, 1], [1, 3], [0, 0], [-1, 2],
                      [1.0, 2], [True, 2], [1, True], '12', None]:
            with self.subTest(count=count), self.assertRaises(ValueError):
                self.public['x']['D'] = count
                choose(self.public, self.votes)
        for side in 'xy':
            self.public[side]['D'] = [0, 0]
        with self.assertRaises(ValueError):
            choose(self.public, self.votes)

    def test_missing_or_extra_candidates_and_slots(self):
        x = self.public['x']
        for bad in [None, {}, {'x': x}, dict(self.public, z=x),
                    dict(self.public, x={}), dict(self.public, y=dict(x, E=[1, 2]))]:
            with self.assertRaises(ValueError):
                choose(bad, self.votes)
